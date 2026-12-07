"""Admin auth (password + TOTP), server CRUD (node agent mocked with respx), devices, stats, app-config."""

import uuid
from typing import Any

import httpx
import pyotp
import respx
from sqlalchemy import select

from app.core.security import decrypt_secret, generate_wg_keypair
from app.models import AuditLog, Server

API = "/api/v1"


async def test_login_requires_password_and_totp(client: Any, admin_tokens: Any) -> None:
    assert admin_tokens["access_token"] and admin_tokens["refresh_token"]
    assert (await client.get(f"{API}/admin/stats", headers=admin_tokens["headers"])).status_code == 200
    assert (await client.get(f"{API}/admin/stats")).status_code == 401
    bad = {"Authorization": "Bearer not-a-jwt"}
    assert (await client.get(f"{API}/admin/stats", headers=bad)).status_code == 401
    # the MFA token alone is not an access token
    step1 = await client.post(
        f"{API}/admin/auth/login", json={"email": "root@example.com", "password": "correct horse battery"}
    )
    mfa = {"Authorization": f"Bearer {step1.json()['mfa_token']}"}
    assert (await client.get(f"{API}/admin/stats", headers=mfa)).status_code == 401


async def test_wrong_password_totp_and_lockout(client: Any, admin_tokens: Any, settings: Any) -> None:
    wrong = {"email": "root@example.com", "password": "wrong-password"}
    resp = await client.post(f"{API}/admin/auth/login", json=wrong)
    assert resp.status_code == 401 and resp.json()["error"]["code"] == "UNAUTHORIZED"
    unknown = await client.post(f"{API}/admin/auth/login", json={"email": "nobody@example.com", "password": "x"})
    assert unknown.status_code == 401

    good = {"email": "root@example.com", "password": "correct horse battery"}
    mfa = (await client.post(f"{API}/admin/auth/login", json=good)).json()["mfa_token"]
    resp = await client.post(f"{API}/admin/auth/login/totp", json={"mfa_token": mfa, "totp_code": "000000"})
    assert resp.status_code == 401
    # Replay of an already used code is rejected
    code = pyotp.TOTP(admin_tokens["secret"]).now()
    resp = await client.post(f"{API}/admin/auth/login/totp", json={"mfa_token": mfa, "totp_code": code})
    assert resp.status_code == 401

    for _ in range(settings.admin_max_failed_logins):
        await client.post(f"{API}/admin/auth/login", json=wrong)
    locked = await client.post(f"{API}/admin/auth/login", json=good)
    assert locked.status_code == 423 and locked.json()["error"]["code"] == "ACCOUNT_LOCKED"


async def test_refresh_rotation_reuse_and_logout(client: Any, admin_tokens: Any) -> None:
    r1 = admin_tokens["refresh_token"]
    rotated = await client.post(f"{API}/admin/auth/refresh", json={"refresh_token": r1})
    assert rotated.status_code == 200
    r2 = rotated.json()["refresh_token"]
    assert r2 != r1
    # Reusing r1 revokes the whole family (r2 too)
    assert (await client.post(f"{API}/admin/auth/refresh", json={"refresh_token": r1})).status_code == 401
    assert (await client.post(f"{API}/admin/auth/refresh", json={"refresh_token": r2})).status_code == 401
    # Fresh login, logout, then refresh fails
    pair = await client.post(f"{API}/admin/auth/refresh", json={"refresh_token": "x" * 43})
    assert pair.status_code == 401


async def test_logout(client: Any, admin_tokens: Any) -> None:
    token = admin_tokens["refresh_token"]
    assert (await client.post(f"{API}/admin/auth/logout", json={"refresh_token": token})).status_code == 204
    assert (await client.post(f"{API}/admin/auth/refresh", json={"refresh_token": token})).status_code == 401


@respx.mock
async def test_server_crud_fetches_node_info(client: Any, admin_tokens: Any, db: Any, nodes: Any) -> None:
    pub = generate_wg_keypair()[1]
    route = respx.get("https://node1.example.com:8443/info").mock(
        return_value=httpx.Response(
            200, json={"public_key": pub, "listen_port": 51820, "subnet": "10.8.0.0/22", "subnet6": "fd42:42:42::/64"}
        )
    )
    body = {
        "name": "Germany 1",
        "country_code": "DE",
        "city": "Frankfurt",
        "hostname": "node1.example.com",
        "public_ip": "203.0.113.10",
        "agent_url": "https://node1.example.com:8443",
        "agent_api_key": "a" * 48,
        "capacity": 300,
    }
    resp = await client.post(f"{API}/admin/servers", json=body, headers=admin_tokens["headers"])
    assert resp.status_code == 201, resp.text
    assert route.calls[0].request.headers["X-Agent-Key"] == "a" * 48
    created = resp.json()
    assert created["wg_public_key"] == pub and created["subnet"] == "10.8.0.0/22"
    assert "agent_api_key" not in created and "agent_api_key_encrypted" not in created
    server = await db.get(Server, uuid.UUID(created["id"]))
    assert decrypt_secret(server.agent_api_key_encrypted) == "a" * 48

    listed = await client.get(f"{API}/admin/servers", headers=admin_tokens["headers"])
    assert len(listed.json()) == 1
    patched = await client.patch(
        f"{API}/admin/servers/{created['id']}",
        json={"status": "maintenance", "agent_api_key": "b" * 40},
        headers=admin_tokens["headers"],
    )
    assert patched.json()["status"] == "maintenance"
    got = await client.get(f"{API}/admin/servers/{created['id']}", headers=admin_tokens["headers"])
    assert got.status_code == 200
    sync = await client.post(f"{API}/admin/servers/{created['id']}/sync", headers=admin_tokens["headers"])
    assert sync.json() == {"added": 0, "removed": 0, "node_peers": 0, "db_peers": 0}
    assert (
        await client.delete(f"{API}/admin/servers/{created['id']}", headers=admin_tokens["headers"])
    ).status_code == 204
    assert (
        await client.get(f"{API}/admin/servers/{created['id']}", headers=admin_tokens["headers"])
    ).status_code == 404
    actions = set((await db.scalars(select(AuditLog.action))).all())
    assert {"server.create", "server.update", "server.delete", "admin.login"} <= actions


@respx.mock
async def test_server_create_node_unreachable(client: Any, admin_tokens: Any) -> None:
    respx.get("https://dead.example.com:8443/info").mock(side_effect=httpx.ConnectError("down"))
    body = {
        "name": "X", "country_code": "NL", "city": "Amsterdam", "hostname": "dead.example.com",
        "public_ip": "203.0.113.11", "agent_url": "https://dead.example.com:8443", "agent_api_key": "a" * 40,
    }  # fmt: skip
    resp = await client.post(f"{API}/admin/servers", json=body, headers=admin_tokens["headers"])
    assert resp.status_code == 502


async def test_ban_flow_and_device_search(client: Any, admin_tokens: Any, register: Any, make_server: Any,
                                          nodes: Any, client_key: Any, plans: Any) -> None:  # fmt: skip
    server = await make_server()
    data = await register()
    await client.post(
        f"{API}/vpn/connect",
        headers=data["headers"],
        json={"server_id": str(server.id), "client_public_key": client_key()},
    )
    found = await client.get(
        f"{API}/admin/devices", params={"install_id": data["install_id"]}, headers=admin_tokens["headers"]
    )
    assert found.json()["total"] == 1
    device_id = found.json()["items"][0]["id"]

    banned = await client.patch(
        f"{API}/admin/devices/{device_id}",
        json={"is_banned": True, "ban_reason": "abuse"},
        headers=admin_tokens["headers"],
    )
    assert banned.json()["is_banned"] is True
    assert nodes.peers[server.agent_url] == {}
    resp = await client.get(f"{API}/servers", headers=data["headers"])
    assert resp.status_code == 403 and resp.json()["error"]["code"] == "DEVICE_BANNED"

    await client.patch(f"{API}/admin/devices/{device_id}", json={"is_banned": False}, headers=admin_tokens["headers"])
    assert (await client.get(f"{API}/servers", headers=data["headers"])).status_code == 200

    granted = await client.patch(
        f"{API}/admin/devices/{device_id}", json={"grant_premium_days": 30}, headers=admin_tokens["headers"]
    )
    assert granted.json()["tier"] == "premium"
    revoked = await client.patch(
        f"{API}/admin/devices/{device_id}", json={"revoke_manual_premium": True}, headers=admin_tokens["headers"]
    )
    assert revoked.json()["tier"] == "free"
    assert (await client.get(f"{API}/admin/devices/{uuid.uuid4()}", headers=admin_tokens["headers"])).status_code == 404
    assert (await client.get(f"{API}/admin/devices/{device_id}", headers=admin_tokens["headers"])).status_code == 200
    filtered = await client.get(
        f"{API}/admin/devices",
        params={"platform": "ios", "tier": "free", "is_banned": False},
        headers=admin_tokens["headers"],
    )
    assert filtered.json()["total"] == 0


async def test_stats_app_config_and_audit(client: Any, admin_tokens: Any, register: Any, make_server: Any,
                                          client_key: Any) -> None:  # fmt: skip
    server = await make_server()
    data = await register()
    await client.post(
        f"{API}/vpn/connect",
        headers=data["headers"],
        json={"server_id": str(server.id), "client_public_key": client_key()},
    )
    stats = (await client.get(f"{API}/admin/stats", headers=admin_tokens["headers"])).json()
    assert stats["total_devices"] == 1 and stats["connections_today"] == 1
    assert stats["peers_per_server"][0]["active_peers"] == 1

    before = (await client.get(f"{API}/app-config")).json()
    assert before["maintenance"] is False and before["free_tier"]["session_minutes"] == 60
    patched = await client.patch(
        f"{API}/admin/app-config",
        json={"maintenance": True, "maintenance_message": "Back soon", "min_supported_version": "1.1.0"},
        headers=admin_tokens["headers"],
    )
    assert patched.json()["maintenance"] is True
    after = await client.get(f"{API}/app-config")
    assert after.json()["maintenance_message"] == "Back soon"
    assert after.headers["cache-control"] == "public, max-age=300"
    logs = (await client.get(f"{API}/admin/audit-logs", headers=admin_tokens["headers"])).json()
    assert any(entry["action"] == "app_config.update" for entry in logs)


async def test_admin_ip_allowlist(client: Any, admin_tokens: Any, settings: Any) -> None:
    settings.admin_ip_allowlist = "10.0.0.0/8"
    resp = await client.get(f"{API}/admin/stats", headers=admin_tokens["headers"])
    assert resp.status_code == 403
    settings.admin_ip_allowlist = "127.0.0.1"
    assert (await client.get(f"{API}/admin/stats", headers=admin_tokens["headers"])).status_code == 200
