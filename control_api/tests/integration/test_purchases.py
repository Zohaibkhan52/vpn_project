"""Store purchases, restore, device limits, unlinking, webhooks and expiry."""

import base64
import json
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select

from app.models import Entitlement, Peer
from app.models.enums import EntitlementStatus
from app.services.store_billing import StoreNotification
from app.workers.jobs import expire_entitlements

API = "/api/v1"


async def _verify_google(
    client: Any, headers: dict[str, str], token: str = "tok-1", product: str = "vpn_monthly"
) -> Any:
    return await client.post(
        f"{API}/purchases/google/verify", headers=headers, json={"product_id": product, "purchase_token": token}
    )


def _push(message_id: str, payload: dict[str, Any]) -> dict[str, Any]:
    data = base64.b64encode(json.dumps({"packageName": "com.example.vpn", **payload}).encode()).decode()
    return {"message": {"messageId": message_id, "data": data}, "subscription": "projects/x/subscriptions/y"}


async def test_plans_listed(client: Any, plans: Any) -> None:
    resp = await client.get(f"{API}/plans")
    assert {p["code"] for p in resp.json()} == {"free", "monthly", "yearly"}


async def test_google_purchase_unlocks_premium(client: Any, plans: Any, register: Any, google: Any, make_server: Any,
                                               client_key: Any) -> None:  # fmt: skip
    premium = await make_server("Premium", premium=True)
    google.set("tok-1")
    data = await register()
    resp = await _verify_google(client, data["headers"])
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["tier"] == "premium" and body["status"] == "active" and body["max_devices"] == 2
    assert google.acknowledged == ["tok-1"]

    me = (await client.get(f"{API}/devices/me", headers=data["headers"])).json()
    assert (
        me["tier"] == "premium" and me["limits"]["allows_premium_servers"] and me["limits"]["session_minutes"] is None
    )

    servers = (await client.get(f"{API}/servers", headers=data["headers"])).json()["servers"]
    assert servers[0]["locked"] is False
    conn = await client.post(
        f"{API}/vpn/connect",
        headers=data["headers"],
        json={"server_id": str(premium.id), "client_public_key": client_key()},
    )
    assert conn.status_code == 200 and conn.json()["session_expires_at"] is None

    # Idempotent: verifying again does not create another entitlement
    assert (await _verify_google(client, data["headers"])).status_code == 200


async def test_restore_and_device_limit(client: Any, plans: Any, register: Any, google: Any) -> None:
    google.set("tok-1")
    a, b, c = await register(), await register("ios"), await register()
    assert (await _verify_google(client, a["headers"])).status_code == 200
    restore = {"store": "google_play", "google": {"product_id": "vpn_monthly", "purchase_token": "tok-1"}}
    resp = await client.post(f"{API}/purchases/restore", headers=b["headers"], json=restore)
    assert resp.status_code == 200 and resp.json()["linked_devices"] == 2

    resp = await client.post(f"{API}/purchases/restore", headers=c["headers"], json=restore)
    assert resp.status_code == 409
    err = resp.json()["error"]
    assert err["code"] == "DEVICE_LIMIT_REACHED"
    linked = err["details"]["linked_devices"]
    assert {d["platform"] for d in linked} == {"android", "ios"}
    assert set(linked[0]) == {"device_id", "platform", "last_seen_at"}  # nothing else is exposed

    # c cannot unlink devices it does not share an entitlement with
    resp = await client.post(f"{API}/purchases/unlink-device/{b['device_id']}", headers=c["headers"])
    assert resp.status_code == 404
    # a frees b's slot, then c can restore
    assert (
        await client.post(f"{API}/purchases/unlink-device/{b['device_id']}", headers=a["headers"])
    ).status_code == 204
    assert (await client.get(f"{API}/devices/me", headers=b["headers"])).json()["tier"] == "free"
    assert (await client.post(f"{API}/purchases/restore", headers=c["headers"], json=restore)).status_code == 200


async def test_invalid_purchases(client: Any, plans: Any, register: Any, google: Any) -> None:
    data = await register()
    resp = await _verify_google(client, data["headers"], token="unknown")
    assert resp.json()["error"]["code"] == "INVALID_PURCHASE"
    google.set("tok-x", product="other_product")
    resp = await _verify_google(client, data["headers"], token="tok-x", product="other_product")
    assert resp.status_code == 400  # unknown product
    google.set("tok-2")
    resp = await _verify_google(client, data["headers"], token="tok-2", product="vpn_yearly")
    assert resp.status_code == 400  # product mismatch
    google.set("tok-3", status=EntitlementStatus.EXPIRED, days=-1)
    resp = await _verify_google(client, data["headers"], token="tok-3")
    assert resp.status_code == 402
    assert resp.json()["error"]["details"]["status"] == "expired"


async def test_apple_purchase_and_restore(client: Any, plans: Any, register: Any, apple: Any) -> None:
    apple.set("jws-token-1", original="1000001")
    data = await register("ios")
    resp = await client.post(
        f"{API}/purchases/apple/verify", headers=data["headers"], json={"signed_transaction": "jws-token-1"}
    )
    assert resp.status_code == 200 and resp.json()["tier"] == "premium"
    other = await register("ios")
    restore = {"store": "app_store", "apple": {"signed_transaction": "jws-token-1"}}
    assert (await client.post(f"{API}/purchases/restore", headers=other["headers"], json=restore)).status_code == 200
    bad = await client.post(
        f"{API}/purchases/apple/verify", headers=data["headers"], json={"signed_transaction": "forged-jws"}
    )
    assert bad.json()["error"]["code"] == "INVALID_PURCHASE"
    invalid = await client.post(f"{API}/purchases/restore", headers=data["headers"], json={"store": "app_store"})
    assert invalid.status_code == 422


async def test_google_webhook_idempotent_and_refund(client: Any, plans: Any, register: Any, google: Any,
                                                    make_server: Any, nodes: Any, client_key: Any, db: Any) -> None:  # fmt: skip
    premium = await make_server("Premium", premium=True)
    google.set("tok-1")
    data = await register()
    await _verify_google(client, data["headers"])
    await client.post(
        f"{API}/vpn/connect",
        headers=data["headers"],
        json={"server_id": str(premium.id), "client_public_key": client_key()},
    )
    assert len(nodes.peers[premium.agent_url]) == 1

    unauth = await client.post(f"{API}/webhooks/google", json=_push("m0", {}), headers={"Authorization": "Bearer bad"})
    assert unauth.status_code == 401

    refund = _push("m1", {"voidedPurchaseNotification": {"purchaseToken": "tok-1", "refundType": 1}})
    headers = {"Authorization": "Bearer good"}
    first = await client.post(f"{API}/webhooks/google", json=refund, headers=headers)
    assert first.json() == {"status": "processed"}
    second = await client.post(f"{API}/webhooks/google", json=refund, headers=headers)
    assert second.json() == {"status": "duplicate"}

    ent = await db.scalar(select(Entitlement))
    await db.refresh(ent)
    assert ent.status == EntitlementStatus.REFUNDED
    assert (await client.get(f"{API}/devices/me", headers=data["headers"])).json()["tier"] == "free"
    assert nodes.peers[premium.agent_url] == {}  # premium peer removed


async def test_google_webhook_renewal_and_upgrade(client: Any, plans: Any, register: Any, google: Any, db: Any) -> None:
    google.set("tok-1")
    data = await register()
    await _verify_google(client, data["headers"])
    google.set("tok-2", product="vpn_yearly", days=365, linked="tok-1")
    note = _push(
        "m2",
        {"subscriptionNotification": {"notificationType": 7, "purchaseToken": "tok-2", "subscriptionId": "vpn_yearly"}},
    )
    resp = await client.post(f"{API}/webhooks/google", json=note, headers={"Authorization": "Bearer good"})
    assert resp.json() == {"status": "processed"}
    me = (await client.get(f"{API}/devices/me", headers=data["headers"])).json()
    assert me["tier"] == "premium" and me["limits"]["max_devices"] == 5

    wrong_pkg = {"message": {"messageId": "m3", "data": base64.b64encode(b'{"packageName":"evil"}').decode()}}
    assert (
        await client.post(f"{API}/webhooks/google", json=wrong_pkg, headers={"Authorization": "Bearer good"})
    ).status_code == 403
    test_note = _push("m4", {"testNotification": {"version": "1.0"}})
    assert (
        await client.post(f"{API}/webhooks/google", json=test_note, headers={"Authorization": "Bearer good"})
    ).status_code == 200


async def test_apple_webhook(client: Any, plans: Any, register: Any, apple: Any, db: Any) -> None:
    apple.set("jws-token-1", original="42")
    data = await register("ios")
    await client.post(
        f"{API}/purchases/apple/verify", headers=data["headers"], json={"signed_transaction": "jws-token-1"}
    )
    expired = apple.tx["jws-token-1"]
    expired.status = EntitlementStatus.EXPIRED
    expired.expires_at = datetime.now(UTC) - timedelta(minutes=1)
    apple.notes["sig-1"] = StoreNotification(
        event_id=str(uuid.uuid4()), event_type="EXPIRED:VOLUNTARY", purchase=expired
    )
    assert (await client.post(f"{API}/webhooks/apple", json={"signedPayload": "sig-1"})).json() == {
        "status": "processed"
    }
    assert (await client.post(f"{API}/webhooks/apple", json={"signedPayload": "sig-1"})).json() == {
        "status": "duplicate"
    }
    assert (await client.post(f"{API}/webhooks/apple", json={"signedPayload": "forged"})).status_code == 403
    assert (await client.post(f"{API}/webhooks/apple", json={})).status_code == 400
    assert (await client.get(f"{API}/devices/me", headers=data["headers"])).json()["tier"] == "free"


async def test_expiry_job_downgrades_and_removes_premium_peers(client: Any, plans: Any, register: Any, google: Any,
                                                               make_server: Any, nodes: Any, client_key: Any,
                                                               db: Any, cache: Any) -> None:  # fmt: skip
    from app.db.session import get_session_factory

    premium = await make_server("Premium", premium=True)
    free = await make_server("Free")
    google.set("tok-1")
    data = await register()
    await _verify_google(client, data["headers"])
    for s in (premium, free):
        r = await client.post(
            f"{API}/vpn/connect",
            headers=data["headers"],
            json={"server_id": str(s.id), "client_public_key": client_key()},
        )
        assert r.status_code == 200
    ent = await db.scalar(select(Entitlement))
    ent.expires_at = datetime.now(UTC) - timedelta(seconds=1)
    await db.commit()

    result = await expire_entitlements(get_session_factory(), cache, nodes.factory)
    assert result == {"devices_downgraded": 1, "peers_revoked": 1}
    await db.refresh(ent)
    assert ent.status == EntitlementStatus.EXPIRED
    assert nodes.peers[premium.agent_url] == {}
    assert len(nodes.peers[free.agent_url]) == 1
    active = (await db.scalars(select(Peer).where(Peer.is_active))).all()
    assert [p.server_id for p in active] == [free.id]
