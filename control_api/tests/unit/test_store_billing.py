"""Google subscription mapping and Apple JWS verification (with a synthetic chain)."""

import time
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest
import respx
from cryptography.hazmat.primitives.asymmetric import ec

from app.models.enums import EntitlementStatus, Store
from app.services.store_billing import StoreVerificationError
from app.services.store_billing.apple import AppStoreClient, map_transaction, verify_apple_jws
from app.services.store_billing.google import GooglePlayClient, map_subscription, parse_rfc3339
from tests.unit.certs import AppleChain


def _sub(state: str, expiry: str = "2030-01-01T00:00:00.123456789Z", **extra: Any) -> dict[str, Any]:
    return {
        "subscriptionState": state,
        "lineItems": [
            {"productId": "vpn_monthly", "expiryTime": expiry, "autoRenewingPlan": {"autoRenewEnabled": True}}
        ],
        **extra,
    }


def test_parse_rfc3339_nanoseconds() -> None:
    assert parse_rfc3339("2030-01-01T00:00:00.123456789Z") == datetime(2030, 1, 1, 0, 0, 0, 123456, tzinfo=UTC)


@pytest.mark.parametrize(
    ("state", "expected"),
    [
        ("SUBSCRIPTION_STATE_ACTIVE", EntitlementStatus.ACTIVE),
        ("SUBSCRIPTION_STATE_CANCELED", EntitlementStatus.ACTIVE),
        ("SUBSCRIPTION_STATE_IN_GRACE_PERIOD", EntitlementStatus.GRACE),
        ("SUBSCRIPTION_STATE_ON_HOLD", EntitlementStatus.EXPIRED),
        ("SUBSCRIPTION_STATE_EXPIRED", EntitlementStatus.EXPIRED),
    ],
)
def test_google_state_mapping(state: str, expected: EntitlementStatus) -> None:
    purchase = map_subscription(_sub(state, acknowledgementState="ACKNOWLEDGEMENT_STATE_PENDING"), "tok")
    assert purchase.status == expected
    assert purchase.store == Store.GOOGLE_PLAY and purchase.product_id == "vpn_monthly"
    assert purchase.needs_acknowledgement and purchase.auto_renew


def test_google_unusable_states() -> None:
    with pytest.raises(StoreVerificationError):
        map_subscription({"subscriptionState": "SUBSCRIPTION_STATE_PENDING"}, "tok")
    with pytest.raises(StoreVerificationError):
        map_subscription({"subscriptionState": "SUBSCRIPTION_STATE_ACTIVE", "lineItems": []}, "tok")


@respx.mock
async def test_google_client_calls_api(monkeypatch: Any) -> None:
    client = GooglePlayClient()

    async def token() -> str:
        return "access"

    monkeypatch.setattr(client, "_token", token)
    base = "https://androidpublisher.googleapis.com/androidpublisher/v3/applications/com.example.vpn"
    get = respx.get(f"{base}/purchases/subscriptionsv2/tokens/a%2Fb").mock(
        return_value=httpx.Response(200, json=_sub("SUBSCRIPTION_STATE_ACTIVE", linkedPurchaseToken="old"))
    )
    ack = respx.post(f"{base}/purchases/subscriptions/vpn_monthly/tokens/a%2Fb:acknowledge").mock(
        return_value=httpx.Response(204)
    )
    purchase = await client.get_subscription("a/b")
    assert purchase.linked_purchase_token == "old"
    assert get.calls[0].request.headers["Authorization"] == "Bearer access"
    await client.acknowledge("vpn_monthly", "a/b")
    assert ack.called
    respx.get(f"{base}/purchases/subscriptionsv2/tokens/gone").mock(return_value=httpx.Response(410))
    with pytest.raises(StoreVerificationError):
        await client.get_subscription("gone")


async def test_google_push_requires_bearer() -> None:
    with pytest.raises(StoreVerificationError):
        await GooglePlayClient().verify_push(None)
    with pytest.raises(StoreVerificationError):
        await GooglePlayClient().verify_push("Bearer x")  # audience not configured


def _tx(**extra: Any) -> dict[str, Any]:
    now_ms = int(time.time() * 1000)
    return {
        "bundleId": "com.example.vpn",
        "productId": "vpn.monthly",
        "originalTransactionId": "1000001",
        "type": "Auto-Renewable Subscription",
        "expiresDate": now_ms + 86_400_000,
        "signedDate": now_ms,
        "environment": "Sandbox",
        **extra,
    }


def test_apple_jws_valid_and_tampered() -> None:
    chain = AppleChain()
    claims = verify_apple_jws(chain.sign(_tx()), chain.root)
    assert claims["originalTransactionId"] == "1000001"

    other = AppleChain()
    with pytest.raises(StoreVerificationError, match="untrusted root"):
        verify_apple_jws(chain.sign(_tx()), other.root)
    with pytest.raises(StoreVerificationError, match="signature"):
        verify_apple_jws(chain.sign(_tx(), signer=ec.generate_private_key(ec.SECP256R1())), chain.root)
    with pytest.raises(StoreVerificationError):
        verify_apple_jws("garbage", chain.root)


def test_apple_mapping() -> None:
    assert map_transaction(_tx()).status == EntitlementStatus.ACTIVE
    assert map_transaction(_tx(expiresDate=1)).status == EntitlementStatus.EXPIRED
    assert map_transaction(_tx(revocationDate=1, revocationReason=0)).status == EntitlementStatus.REFUNDED
    assert map_transaction(_tx(), 5).status == EntitlementStatus.REVOKED
    grace_end = int((datetime.now(UTC) + timedelta(days=16)).timestamp() * 1000)
    grace = map_transaction(_tx(), 4, {"gracePeriodExpiresDate": grace_end, "autoRenewStatus": 1})
    assert grace.status == EntitlementStatus.GRACE and grace.auto_renew
    assert int(grace.expires_at.timestamp() * 1000) == grace_end  # type: ignore[union-attr]


async def test_apple_client_verify_and_notification(settings: Any) -> None:
    chain = AppleChain()
    client = AppStoreClient(root_pem=chain.root_pem)
    purchase = await client.verify_transaction(chain.sign(_tx()))
    assert purchase.original_transaction_id == "1000001" and purchase.status == EntitlementStatus.ACTIVE
    with pytest.raises(StoreVerificationError):
        await client.verify_transaction(chain.sign(_tx(bundleId="com.evil")))
    with pytest.raises(StoreVerificationError):
        await client.verify_transaction(chain.sign(_tx(type="Consumable")))

    payload = {
        "notificationType": "REFUND",
        "notificationUUID": str(uuid.uuid4()),
        "signedDate": int(time.time() * 1000),
        "data": {"bundleId": "com.example.vpn", "signedTransactionInfo": chain.sign(_tx()), "status": 1},
    }
    note = await client.parse_notification(chain.sign(payload))
    assert note.event_type == "REFUND" and note.purchase and note.purchase.status == EntitlementStatus.REFUNDED


@respx.mock
async def test_apple_client_uses_status_api(settings: Any, tmp_path: Any) -> None:
    from cryptography.hazmat.primitives import serialization

    chain = AppleChain()
    key = ec.generate_private_key(ec.SECP256R1())
    key_path = tmp_path / "key.p8"
    key_path.write_bytes(
        key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
    )
    settings.apple_issuer_id, settings.apple_key_id, settings.apple_private_key_path = "iss", "kid", str(key_path)
    latest = chain.sign(_tx(expiresDate=int(time.time() * 1000) + 999_000))
    route = respx.get("https://api.storekit-sandbox.itunes.apple.com/inApps/v1/subscriptions/1000001").mock(
        return_value=httpx.Response(
            200,
            json={
                "data": [
                    {
                        "lastTransactions": [
                            {"originalTransactionId": "1000001", "status": 4, "signedTransactionInfo": latest}
                        ]
                    }
                ]
            },
        )
    )
    purchase = await AppStoreClient(root_pem=chain.root_pem).verify_transaction(chain.sign(_tx()))
    assert route.called and purchase.status == EntitlementStatus.GRACE
    assert route.calls[0].request.headers["Authorization"].startswith("Bearer ")
