"""The connect flow end-to-end (node agent faked)."""

from __future__ import annotations

import asyncio
import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select

from app.core.security import decrypt_secret
from app.models import Peer
from app.models.enums import ServerStatus
from app.repositories import DeviceRepository

API = "/api/v1"


async def _connect(client: Any, headers: dict[str, str], server_id: Any, key: str | None) -> Any:
    body: dict[str, Any] = {"server_id": str(server_id)}
    if key:
        body["client_public_key"] = key
    return await client.post(f"{API}/vpn/connect", headers=headers, json=body)


async def test_connect_free_server_returns_config(client: Any, register: Any, make_server: Any, nodes: Any,
                                                  client_key: Any) -> None:  # fmt: skip
    server = await make_server()
    data = await register()
    key = client_key()
    resp = await _connect(client, data["headers"], server.id, key)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["server"] == {"id": str(server.id), "name": "Germany 1", "country_code": "DE"}
    assert body["session_expires_at"] is not None
    config = body["config"]
    assert "PrivateKey = __CLIENT__" in config
    assert "Address = 10.8.0.2/32, fd42:42:42::2/128" in config
    assert "AllowedIPs = 0.0.0.0/0, ::/0" in config
    assert "MTU = 1280" in config
    assert f"PublicKey = {server.wg_public_key}" in config
    assert "Endpoint = 203.0.113.10:51820" in config
    assert nodes.peers[server.agent_url][key].allowed_ip == "10.8.0.2"


async def test_reconnect_reuses_peer_and_rotates_key(client: Any, register: Any, make_server: Any, nodes: Any,
                                                     client_key: Any) -> None:  # fmt: skip
    server = await make_server()
    data = await register()
    k1, k2 = client_key(), client_key()
    first = (await _connect(client, data["headers"], server.id, k1)).json()
    again = (await _connect(client, data["headers"], server.id, k1)).json()
    assert first["peer_id"] == again["peer_id"]
    rotated = (await _connect(client, data["headers"], server.id, k2)).json()
    assert rotated["peer_id"] == first["peer_id"]
    assert set(nodes.peers[server.agent_url]) == {k2}


async def test_premium_server_requires_premium(client: Any, register: Any, make_server: Any, client_key: Any) -> None:
    server = await make_server(premium=True)
    data = await register()
    resp = await _connect(client, data["headers"], server.id, client_key())
    assert resp.status_code == 402
    assert resp.json()["error"]["code"] == "PREMIUM_REQUIRED"


async def test_node_failure_rolls_back(client: Any, register: Any, make_server: Any, nodes: Any, client_key: Any,
                                       db: Any) -> None:  # fmt: skip
    server = await make_server()
    nodes.failing.add(server.agent_url)
    data = await register()
    resp = await _connect(client, data["headers"], server.id, client_key())
    assert resp.status_code == 503
    assert resp.json()["error"]["code"] == "SERVER_UNAVAILABLE"
    assert (await db.scalars(select(Peer))).all() == []


async def test_offline_server_unavailable_and_unknown_404(client: Any, register: Any, make_server: Any,
                                                          client_key: Any) -> None:  # fmt: skip
    server = await make_server(status=ServerStatus.OFFLINE)
    data = await register()
    assert (await _connect(client, data["headers"], server.id, client_key())).status_code == 503
    resp = await _connect(client, data["headers"], uuid.uuid4(), client_key())
    assert resp.status_code == 404


async def test_server_full(client: Any, register: Any, make_server: Any, client_key: Any) -> None:
    server = await make_server(capacity=1)
    a, b = await register(), await register()
    assert (await _connect(client, a["headers"], server.id, client_key())).status_code == 200
    resp = await _connect(client, b["headers"], server.id, client_key())
    assert resp.status_code == 503
    assert resp.json()["error"]["code"] == "SERVER_FULL"


async def test_subnet_exhaustion_is_server_full(client: Any, register: Any, make_server: Any, client_key: Any) -> None:
    server = await make_server(subnet="10.9.0.0/30")  # only one host after skipping .0/.1/.3
    a, b = await register(), await register()
    assert (await _connect(client, a["headers"], server.id, client_key())).status_code == 200
    assert (await _connect(client, b["headers"], server.id, client_key())).json()["error"]["code"] == "SERVER_FULL"


async def test_auto_picks_lowest_load(client: Any, register: Any, make_server: Any, client_key: Any, db: Any) -> None:
    busy = await make_server("Busy", capacity=10)
    idle = await make_server("Idle", capacity=1000)
    await make_server("Premium", premium=True)
    busy.current_load = 5
    await db.commit()
    data = await register()
    resp = await client.post(
        f"{API}/vpn/connect", headers=data["headers"], json={"server_id": "auto", "client_public_key": client_key()}
    )
    assert resp.json()["server"]["id"] == str(idle.id)


async def test_auto_without_servers(client: Any, register: Any, client_key: Any, engine: Any) -> None:
    data = await register()
    resp = await client.post(
        f"{API}/vpn/connect", headers=data["headers"], json={"server_id": "auto", "client_public_key": client_key()}
    )
    assert resp.status_code == 503


async def test_client_key_required_and_validated(client: Any, register: Any, make_server: Any) -> None:
    server = await make_server()
    data = await register()
    resp = await _connect(client, data["headers"], server.id, None)
    assert resp.status_code == 422
    resp = await _connect(client, data["headers"], server.id, "not-a-key")
    assert resp.json()["error"]["code"] == "VALIDATION_ERROR"


async def test_server_generated_keys_mode(client: Any, register: Any, make_server: Any, settings: Any, db: Any) -> None:
    settings.client_generated_keys = False
    server = await make_server()
    data = await register()
    body = (await _connect(client, data["headers"], server.id, None)).json()
    priv_line = next(line for line in body["config"].splitlines() if line.startswith("PrivateKey"))
    priv = priv_line.split(" = ", 1)[1]
    assert priv != "__CLIENT__"
    peer = await db.get(Peer, uuid.UUID(body["peer_id"]))
    assert peer.private_key_encrypted and decrypt_secret(peer.private_key_encrypted) == priv
    again = (await _connect(client, data["headers"], server.id, None)).json()
    assert again["config"] == body["config"]


async def test_peer_cap_evicts_oldest(client: Any, register: Any, make_server: Any, settings: Any, nodes: Any,
                                      client_key: Any, db: Any) -> None:  # fmt: skip
    settings.max_active_peers_per_device = 2
    servers = [await make_server(f"S{i}") for i in range(3)]
    data = await register()
    for s in servers:
        assert (await _connect(client, data["headers"], s.id, client_key())).status_code == 200
    active = (await db.scalars(select(Peer).where(Peer.is_active))).all()
    assert len(active) == 2
    assert nodes.peers[servers[0].agent_url] == {}


async def test_disconnect_and_revoke(client: Any, register: Any, make_server: Any, nodes: Any, client_key: Any,
                                     db: Any) -> None:  # fmt: skip
    server = await make_server()
    data = await register()
    body = (await _connect(client, data["headers"], server.id, client_key())).json()
    assert (await client.post(f"{API}/vpn/disconnect", headers=data["headers"], json={})).status_code == 204
    peer = await db.get(Peer, uuid.UUID(body["peer_id"]))
    await db.refresh(peer)
    assert peer.is_active and peer.session_expires_at <= datetime.now(UTC)

    other = await register()
    resp = await client.delete(f"{API}/vpn/peers/{body['peer_id']}", headers=other["headers"])
    assert resp.status_code == 404  # not the owner
    resp = await client.delete(f"{API}/vpn/peers/{body['peer_id']}", headers=data["headers"])
    assert resp.status_code == 204
    assert nodes.peers[server.agent_url] == {}
    await db.refresh(peer)
    assert not peer.is_active and peer.revoked_at is not None


async def test_free_daily_data_limit(client: Any, register: Any, make_server: Any, settings: Any, db: Any,
                                     client_key: Any) -> None:  # fmt: skip
    settings.free_daily_data_mb = 100
    server = await make_server()
    data = await register()
    device_id = uuid.UUID(data["device_id"])
    await DeviceRepository(db).add_usage(device_id, datetime.now(UTC).date(), bytes_used=101 * 1024 * 1024)
    await db.commit()
    resp = await _connect(client, data["headers"], server.id, client_key())
    assert resp.status_code == 403
    assert resp.json()["error"]["code"] == "FREE_LIMIT_REACHED"


async def test_free_tier_disabled(client: Any, register: Any, make_server: Any, settings: Any, client_key: Any) -> None:
    settings.free_tier_enabled = False
    server = await make_server()
    data = await register()
    resp = await _connect(client, data["headers"], server.id, client_key())
    assert resp.json()["error"]["code"] == "PREMIUM_REQUIRED"


async def test_speed_cap_passed_to_node(client: Any, register: Any, make_server: Any, settings: Any, nodes: Any,
                                        client_key: Any) -> None:  # fmt: skip
    settings.free_speed_limit_mbps = 10
    server = await make_server()
    data = await register()
    key = client_key()
    await _connect(client, data["headers"], server.id, key)
    assert nodes.peers[server.agent_url][key].rate == 10


async def test_concurrent_connects_get_unique_ips(client: Any, register: Any, make_server: Any, client_key: Any,
                                                  db: Any) -> None:  # fmt: skip
    server = await make_server()
    devices = [await register() for _ in range(8)]
    results = await asyncio.gather(*[_connect(client, d["headers"], server.id, client_key()) for d in devices])
    assert all(r.status_code == 200 for r in results), [r.text for r in results]
    ips = [p.assigned_ip for p in (await db.scalars(select(Peer).where(Peer.is_active))).all()]
    assert len(ips) == 8 and len(set(ips)) == 8


async def test_banned_device_cannot_connect(client: Any, register: Any, make_server: Any, db: Any, cache: Any,
                                            client_key: Any) -> None:  # fmt: skip
    from app.services.admin_auth_service import AdminAuthService
    from app.services.device_service import DeviceService

    server = await make_server()
    data = await register()
    admin, _ = await AdminAuthService(db, cache).create_admin("mod@example.com", "correct horse battery")
    await DeviceService(db, cache).set_ban(uuid.UUID(data["device_id"]), True, "abuse", admin.id)
    resp = await _connect(client, data["headers"], server.id, client_key())
    assert resp.status_code == 403
    assert resp.json()["error"]["code"] == "DEVICE_BANNED"
