"""Background jobs, cron endpoint, server list, health/ready/metrics, error format, rate limits."""

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select

from app.core.rate_limit import limiter
from app.db.session import get_session_factory
from app.models import Device, Peer, Server
from app.models.enums import AttestationStatus, ServerStatus
from app.repositories import DeviceRepository
from app.workers import jobs

API = "/api/v1"


async def _connect(client: Any, headers: dict[str, str], server: Server, key: str) -> Any:
    return await client.post(
        f"{API}/vpn/connect", headers=headers, json={"server_id": str(server.id), "client_public_key": key}
    )


async def test_server_list_locks_and_hides_offline(client: Any, register: Any, make_server: Any, nodes: Any,
                                                   cache: Any, db: Any) -> None:  # fmt: skip
    free = await make_server("Free")
    await make_server("Premium", premium=True)
    down = await make_server("Down")
    data = await register()
    servers = (await client.get(f"{API}/servers", headers=data["headers"])).json()["servers"]
    assert {s["name"]: s["locked"] for s in servers} == {"Free": False, "Premium": True, "Down": False}

    nodes.failing.add(down.agent_url)
    for _ in range(3):
        await jobs.node_health(get_session_factory(), cache, nodes.factory)
    names = {s["name"] for s in (await client.get(f"{API}/servers", headers=data["headers"])).json()["servers"]}
    assert names == {"Free", "Premium"}
    rec = (await client.get(f"{API}/servers/recommended", headers=data["headers"])).json()
    assert rec["id"] == str(free.id)

    nodes.failing.clear()
    await jobs.node_health(get_session_factory(), cache, nodes.factory)
    await db.refresh(down)
    assert down.status == ServerStatus.ONLINE and down.health_failures == 0


async def test_unverified_devices_limited_servers(client: Any, register: Any, make_server: Any, settings: Any) -> None:
    settings.unverified_max_free_servers = 1
    await make_server("A")
    await make_server("B")
    data = await register()
    servers = (await client.get(f"{API}/servers", headers=data["headers"])).json()["servers"]
    assert sum(not s["locked"] for s in servers) == 1


async def test_stats_job_records_usage_and_enforces_cap(client: Any, register: Any, make_server: Any, nodes: Any,
                                                        cache: Any, settings: Any, db: Any, client_key: Any) -> None:  # fmt: skip
    settings.free_daily_data_mb = 1
    server = await make_server()
    data = await register()
    key = client_key()
    assert (await _connect(client, data["headers"], server, key)).status_code == 200
    node_peer = nodes.peers[server.agent_url][key]
    node_peer.rx, node_peer.tx, node_peer.handshake = 600_000, 600_000, int(datetime.now(UTC).timestamp())

    result = await jobs.node_stats(get_session_factory(), cache, nodes.factory)
    assert result == {"peers_updated": 1, "peers_revoked_for_cap": 1}
    usage = await DeviceRepository(db).get_usage(uuid.UUID(data["device_id"]), datetime.now(UTC).date())
    assert usage.bytes_used == 1_200_000
    assert nodes.peers[server.agent_url] == {}
    resp = await _connect(client, data["headers"], server, client_key())
    assert resp.json()["error"]["code"] == "FREE_LIMIT_REACHED"


async def test_session_expiry_job(client: Any, register: Any, make_server: Any, nodes: Any, cache: Any, db: Any,
                                  client_key: Any) -> None:  # fmt: skip
    server = await make_server()
    data = await register()
    body = (await _connect(client, data["headers"], server, client_key())).json()
    peer = await db.get(Peer, uuid.UUID(body["peer_id"]))
    peer.session_expires_at = datetime.now(UTC) - timedelta(seconds=1)
    await db.commit()
    assert await jobs.expire_sessions(get_session_factory(), cache, nodes.factory) == {"revoked": 1}
    assert nodes.peers[server.agent_url] == {}
    # reconnect allowed after the session ended
    assert (await _connect(client, data["headers"], server, client_key())).status_code == 200


async def test_daily_cleanup(client: Any, register: Any, make_server: Any, nodes: Any, cache: Any, db: Any,
                             client_key: Any) -> None:  # fmt: skip
    server = await make_server()
    stale_dev, old_dev = await register(), await register()
    body = (await _connect(client, stale_dev["headers"], server, client_key())).json()
    peer = await db.get(Peer, uuid.UUID(body["peer_id"]))
    peer.created_at = datetime.now(UTC) - timedelta(days=8)
    old = await db.scalar(select(Device).where(Device.install_id == old_dev["install_id"]))
    old.last_seen_at = datetime.now(UTC) - timedelta(days=181)
    await db.commit()
    result = await jobs.daily_cleanup(get_session_factory(), cache, nodes.factory)
    assert result == {"stale_peers_revoked": 1, "devices_deleted": 1}
    db.expire_all()
    assert await db.scalar(select(Device).where(Device.install_id == old_dev["install_id"])) is None


async def test_reconcile_job(
    client: Any, register: Any, make_server: Any, nodes: Any, cache: Any, client_key: Any
) -> None:
    server = await make_server()
    data = await register()
    key = client_key()
    await _connect(client, data["headers"], server, key)
    nodes.peers[server.agent_url].clear()  # node lost the peer (e.g. rebuilt)
    from tests.conftest import FakeNodePeer

    nodes.peers[server.agent_url]["orphan" + "A" * 37 + "="] = FakeNodePeer("10.8.0.99", None, None)
    result = await jobs.reconcile_peers(get_session_factory(), cache, nodes.factory)
    assert result[str(server.id)]["added"] == 1 and result[str(server.id)]["removed"] == 1
    assert set(nodes.peers[server.agent_url]) == {key}
    nodes.failing.add(server.agent_url)
    assert (await jobs.reconcile_peers(get_session_factory(), cache, nodes.factory))[str(server.id)] == {
        "error": "unreachable"
    }


async def test_cron_endpoint_requires_secret(client: Any, engine: Any) -> None:
    assert (await client.post("/internal/cron/expire_sessions")).status_code == 401
    assert (await client.post("/internal/cron/expire_sessions", headers={"X-Cron-Secret": "wrong"})).status_code == 401
    ok = await client.get("/internal/cron/expire_sessions", headers={"Authorization": "Bearer test-cron-secret"})
    assert ok.status_code == 200 and ok.json() == {"job": "expire_sessions", "result": {"revoked": 0}}
    post = await client.post("/internal/cron/expire_entitlements", headers={"X-Cron-Secret": "test-cron-secret"})
    assert post.status_code == 200
    missing = await client.post("/internal/cron/nope", headers={"X-Cron-Secret": "test-cron-secret"})
    assert missing.status_code == 404


async def test_health_ready_metrics_headers(client: Any, engine: Any) -> None:
    assert (await client.get("/health")).json() == {"status": "ok"}
    ready = await client.get("/ready")
    assert ready.status_code == 200 and ready.json()["checks"] == {"database": "ok", "cache": "ok"}
    assert (await client.get("/metrics")).status_code == 200
    resp = await client.get(f"{API}/app-config", headers={"X-Request-ID": "abcdef1234567890"})
    assert resp.headers["x-request-id"] == "abcdef1234567890"
    assert resp.headers["x-content-type-options"] == "nosniff"
    assert "max-age" in resp.headers["strict-transport-security"]
    missing = await client.get(f"{API}/nope")
    assert missing.status_code == 404
    assert set(missing.json()["error"]) == {"code", "message", "request_id"}


async def test_rate_limits(client: Any, register: Any, make_server: Any, settings: Any, client_key: Any) -> None:
    import uuid as _uuid

    limiter.enabled = True
    limiter.reset()
    settings.rate_limit_register = "2/hour"
    body = {"platform": "android", "app_version": "1.2.0", "os_version": "14"}
    codes = [
        (await client.post(f"{API}/devices/register", json={**body, "install_id": str(_uuid.uuid4())})).status_code
        for _ in range(3)
    ]
    assert codes == [201, 201, 429]
    resp = await client.post(f"{API}/devices/register", json={**body, "install_id": str(_uuid.uuid4())})
    assert resp.json()["error"]["code"] == "RATE_LIMITED"

    settings.rate_limit_connect = "1/minute"
    limiter.reset()
    server = await make_server()
    data = await register()
    assert (await _connect(client, data["headers"], server, client_key())).status_code == 200
    assert (await _connect(client, data["headers"], server, client_key())).status_code == 429
    other = await register()  # per-device key: another device is not affected
    assert (await _connect(client, other["headers"], server, client_key())).status_code == 200


async def test_attestation_status_recorded_verified(client: Any, monkeypatch: Any, db: Any, engine: Any) -> None:
    from app.services.attestation_service import AttestationResult

    async def ok(self: Any, *args: Any) -> AttestationResult:
        return AttestationResult(AttestationStatus.VERIFIED, key_id="kid")

    monkeypatch.setattr("app.services.attestation_service.AttestationService.attest", ok)
    install = str(uuid.uuid4())
    body = {"install_id": install, "platform": "ios", "app_version": "1.2.0", "os_version": "17"}
    assert (await client.post(f"{API}/devices/register", json=body)).status_code == 201
    device = await db.scalar(select(Device).where(Device.install_id == install))
    assert device.attestation_status == AttestationStatus.VERIFIED and device.attestation_key_id == "kid"
