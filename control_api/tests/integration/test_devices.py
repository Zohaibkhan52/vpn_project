"""Device registration, auth, rotation, deletion, bans, app-version checks."""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import select

from app.models import Device
from app.models.enums import AttestationStatus
from app.services.attestation_service import AttestationResult

API = "/api/v1"


async def test_register_new_device_returns_token_once(client: Any, register: Any, db: Any) -> None:
    data = await register()
    assert data["tier"] == "free"
    assert len(data["device_token"]) >= 43
    device = await db.scalar(select(Device).where(Device.install_id == data["install_id"]))
    assert device.token_hash != data["device_token"]  # only the hash is stored
    assert len(device.token_hash) == 64
    assert device.attestation_status == AttestationStatus.UNVERIFIED


async def test_register_duplicate_without_attestation_conflicts(client: Any, register: Any) -> None:
    data = await register()
    body = {"install_id": data["install_id"], "platform": "android", "app_version": "1.2.0", "os_version": "14"}
    resp = await client.post(f"{API}/devices/register", json=body)
    assert resp.status_code == 409
    assert resp.json()["error"]["code"] == "DEVICE_EXISTS"
    assert resp.json()["error"]["request_id"]


async def test_reinstall_with_verified_attestation_rotates_token(client: Any, register: Any, monkeypatch: Any) -> None:
    data = await register()

    async def ok(self: Any, platform: Any, token: Any, challenge: Any, key_id: Any) -> AttestationResult:
        return AttestationResult(AttestationStatus.VERIFIED)

    monkeypatch.setattr("app.services.attestation_service.AttestationService.attest", ok)
    body = {
        "install_id": data["install_id"],
        "platform": "android",
        "app_version": "1.3.0",
        "os_version": "15",
        "attestation_token": "tok",
        "challenge": "c",
    }
    resp = await client.post(f"{API}/devices/register", json=body)
    assert resp.status_code == 201
    new_token = resp.json()["device_token"]
    assert new_token != data["device_token"]
    assert (await client.get(f"{API}/devices/me", headers=data["headers"])).status_code == 401
    me = await client.get(f"{API}/devices/me", headers={"Authorization": f"Device {new_token}"})
    assert me.status_code == 200


async def test_enforce_mode_rejects_unattested(client: Any, settings: Any) -> None:
    settings.attestation_mode = "enforce"
    body = {"install_id": str(uuid.uuid4()), "platform": "ios", "app_version": "1.2.0", "os_version": "17.1"}
    resp = await client.post(f"{API}/devices/register", json=body)
    assert resp.status_code == 403
    assert resp.json()["error"]["code"] == "ATTESTATION_FAILED"


async def test_challenge_is_single_use(client: Any, cache: Any) -> None:
    from app.services.attestation_service import consume_challenge

    resp = await client.post(f"{API}/devices/challenge")
    challenge = resp.json()["challenge"]
    assert await consume_challenge(cache, challenge) is True
    assert await consume_challenge(cache, challenge) is False


async def test_invalid_challenge_marks_attestation_failed(client: Any, db: Any) -> None:
    body = {
        "install_id": str(uuid.uuid4()),
        "platform": "android",
        "app_version": "1.2.0",
        "os_version": "14",
        "attestation_token": "x",
        "challenge": "never-issued",
    }
    resp = await client.post(f"{API}/devices/register", json=body)
    assert resp.status_code == 201  # log mode: allowed but recorded
    device = await db.scalar(select(Device).where(Device.install_id == body["install_id"]))
    assert device.attestation_status == AttestationStatus.FAILED


async def test_me_and_rotate_token(client: Any, register: Any) -> None:
    data = await register()
    me = await client.get(f"{API}/devices/me", headers=data["headers"])
    assert me.status_code == 200
    body = me.json()
    assert body["tier"] == "free"
    assert body["limits"]["allows_premium_servers"] is False
    assert body["limits"]["session_minutes"] == 60
    assert body["linked_device_count"] == 1

    rotated = await client.post(f"{API}/devices/rotate-token", headers=data["headers"])
    assert rotated.status_code == 200
    assert (await client.get(f"{API}/devices/me", headers=data["headers"])).status_code == 401
    new_headers = {"Authorization": f"Device {rotated.json()['device_token']}"}
    assert (await client.get(f"{API}/devices/me", headers=new_headers)).status_code == 200


async def test_missing_or_bad_token(client: Any, engine: Any) -> None:
    for headers in ({}, {"Authorization": "Bearer x"}, {"Authorization": "Device nope"}):
        resp = await client.get(f"{API}/devices/me", headers=headers)
        assert resp.status_code == 401
        assert resp.json()["error"]["code"] == "DEVICE_NOT_REGISTERED"


async def test_delete_device_revokes_peers(client: Any, register: Any, make_server: Any, nodes: Any,
                                           client_key: Any, db: Any) -> None:  # fmt: skip
    server = await make_server()
    data = await register()
    resp = await client.post(
        f"{API}/vpn/connect",
        headers=data["headers"],
        json={"server_id": str(server.id), "client_public_key": client_key()},
    )
    assert resp.status_code == 200
    assert len(nodes.peers[server.agent_url]) == 1
    assert (await client.delete(f"{API}/devices/me", headers=data["headers"])).status_code == 204
    assert nodes.peers[server.agent_url] == {}
    assert (await client.get(f"{API}/devices/me", headers=data["headers"])).status_code == 401
    assert await db.scalar(select(Device).where(Device.install_id == data["install_id"])) is None


async def test_app_update_required(client: Any, register: Any, settings: Any) -> None:
    settings.min_supported_app_version = "2.0.0"
    body = {"install_id": str(uuid.uuid4()), "platform": "android", "app_version": "1.9.9", "os_version": "14"}
    resp = await client.post(f"{API}/devices/register", json=body)
    assert resp.status_code == 426
    assert resp.json()["error"]["code"] == "APP_UPDATE_REQUIRED"
    data = await register(app_version="2.1.0")
    resp = await client.get(f"{API}/devices/me", headers={**data["headers"], "X-App-Version": "1.0.0"})
    assert resp.json()["error"]["code"] == "APP_UPDATE_REQUIRED"


async def test_last_seen_updated_in_background(client: Any, register: Any, db: Any) -> None:
    data = await register()
    await client.get(f"{API}/devices/me", headers=data["headers"])
    device = await db.scalar(select(Device).where(Device.install_id == data["install_id"]))
    assert device.last_seen_at is not None
    assert device.last_ip_hash and len(device.last_ip_hash) == 64
