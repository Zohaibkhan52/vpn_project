"""Agent HTTP API: key check, endpoints and error mapping."""

import base64
from typing import Any
from urllib.parse import quote

import pytest
from fastapi.testclient import TestClient

from tests.conftest import SERVER_PUB

KEY = base64.b64encode(b"/" * 32).decode()  # contains '/' and '+'-like chars → URL-encoding path
AUTH = {"X-Agent-Key": "k" * 40}


@pytest.fixture
def client(wg: Any, agent_settings: Any) -> Any:
    from app.config import get_settings
    from app.main import create_app

    app = create_app(wg)
    app.dependency_overrides[get_settings] = lambda: agent_settings
    with TestClient(app) as c:
        yield c


def test_requires_agent_key(client: Any) -> None:
    assert client.get("/health").status_code == 401
    assert client.get("/health", headers={"X-Agent-Key": "wrong"}).status_code == 401


def test_health_and_info(client: Any) -> None:
    health = client.get("/health", headers=AUTH).json()
    assert health["wireguard_up"] is True and health["peer_count"] == 0
    assert {"cpu_percent", "memory_percent", "uptime_sec"} <= set(health)
    info = client.get("/info", headers=AUTH).json()
    assert info == {
        "public_key": SERVER_PUB,
        "listen_port": 51820,
        "subnet": "10.8.0.0/22",
        "subnet6": "fd42:42:42::/64",
    }


def test_peer_lifecycle(client: Any, runner: Any) -> None:
    resp = client.post("/peers", headers=AUTH, json={"public_key": KEY, "allowed_ip": "10.8.0.2"})
    assert resp.status_code == 200
    peers = client.get("/peers", headers=AUTH).json()["peers"]
    assert peers[0]["public_key"] == KEY
    assert client.delete(f"/peers/{quote(KEY, safe='')}", headers=AUTH).status_code == 204
    assert client.delete(f"/peers/{quote(KEY, safe='')}", headers=AUTH).status_code == 204  # idempotent
    assert client.get("/peers", headers=AUTH).json()["peers"] == []


def test_validation_and_command_errors(client: Any, runner: Any) -> None:
    resp = client.post("/peers", headers=AUTH, json={"public_key": "A" * 44, "allowed_ip": "10.8.0.2"})
    assert resp.status_code == 422
    resp = client.post("/peers", headers=AUTH, json={"public_key": KEY, "allowed_ip": "8.8.8.8"})
    assert resp.status_code == 422
    runner.fail_on = "set"
    resp = client.post("/peers", headers=AUTH, json={"public_key": KEY, "allowed_ip": "10.8.0.2"})
    assert resp.status_code == 500 and "boom" not in resp.text
    runner.fail_on = "dump"
    assert client.get("/peers", headers=AUTH).status_code == 500
    runner.fail_on = "public-key"
    assert client.get("/info", headers=AUTH).status_code == 500
