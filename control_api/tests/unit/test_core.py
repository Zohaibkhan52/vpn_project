"""Security helpers, IP allocator, config rendering, logging redaction, versions, settings, cache."""

import base64
from datetime import date, timedelta
from typing import Any

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey

from app.core import security
from app.core.cache import MemoryCache
from app.core.config import Settings
from app.core.logging import REDACTED, redact_processor
from app.core.middleware import ip_allowed
from app.services.device_service import is_version_supported, parse_version
from app.services.ip_allocator import SubnetExhaustedError, ipv6_for, pick_lowest_free
from app.services.wg_config import render_client_config


def test_token_generation_and_hashing() -> None:
    a, b = security.generate_token(), security.generate_token()
    assert a != b and len(base64.urlsafe_b64decode(a + "=")) == 32
    assert security.hash_token(a) == security.hash_token(a) != security.hash_token(b)
    assert len(security.hash_token(a)) == 64
    assert security.constant_time_equals("x", "x") and not security.constant_time_equals("x", "y")


def test_ip_hash_rotates_daily() -> None:
    today = date(2026, 12, 6)
    assert security.hash_ip("1.2.3.4", today) == security.hash_ip("1.2.3.4", today)
    assert security.hash_ip("1.2.3.4", today) != security.hash_ip("1.2.3.4", today + timedelta(days=1))
    assert "1.2.3.4" not in security.hash_ip("1.2.3.4", today)


def test_fernet_roundtrip_and_tamper() -> None:
    enc = security.encrypt_secret("secret")
    assert enc != "secret" and security.decrypt_secret(enc) == "secret"
    with pytest.raises(ValueError):
        security.decrypt_secret(enc[:-4] + "AAAA")


def test_password_hashing() -> None:
    h = security.hash_password("hunter2hunter2")
    assert h.startswith("$argon2id$")
    assert security.verify_password(h, "hunter2hunter2") and not security.verify_password(h, "nope")
    assert not security.verify_password("not-a-hash", "x")
    security.burn_password_check("x")


def test_admin_jwt_types() -> None:
    import uuid

    admin_id = uuid.uuid4()
    token = security.create_admin_jwt(admin_id, "access", timedelta(minutes=5))
    assert security.decode_admin_jwt(token, "access") == admin_id
    with pytest.raises(ValueError):
        security.decode_admin_jwt(token, "mfa")
    with pytest.raises(ValueError):
        security.decode_admin_jwt(security.create_admin_jwt(admin_id, "access", timedelta(seconds=-5)), "access")
    with pytest.raises(ValueError):
        security.decode_admin_jwt("garbage", "access")


def test_wg_keys() -> None:
    priv, pub = security.generate_wg_keypair()
    assert security.is_valid_wg_key(priv) and security.is_valid_wg_key(pub)
    raw = base64.b64decode(priv)
    derived = (
        X25519PrivateKey.from_private_bytes(raw)
        .public_key()
        .public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    )
    assert base64.b64encode(derived).decode() == pub
    for bad in ("", "abc", "A" * 44, base64.b64encode(b"x" * 31).decode(), base64.b64encode(b"x" * 33).decode(), None):
        assert not security.is_valid_wg_key(bad)  # type: ignore[arg-type]


def test_ip_allocator() -> None:
    assert pick_lowest_free("10.8.0.0/24", []) == "10.8.0.2"
    assert pick_lowest_free("10.8.0.0/24", ["10.8.0.2", "10.8.0.3"]) == "10.8.0.4"
    assert pick_lowest_free("10.8.0.0/24", ["10.8.0.3"]) == "10.8.0.2"
    used = [f"10.8.0.{i}" for i in range(2, 255)]
    with pytest.raises(SubnetExhaustedError):
        pick_lowest_free("10.8.0.0/24", used)  # .255 broadcast never handed out
    assert pick_lowest_free("10.8.0.0/22", used) == "10.8.0.255"  # inside a /22 .255 is a normal host
    with pytest.raises(ValueError):
        pick_lowest_free("fd00::/64", [])
    assert ipv6_for("10.8.0.15", "10.8.0.0/22", "fd42:42:42::/64") == "fd42:42:42::f"
    assert ipv6_for("10.8.1.0", "10.8.0.0/22", "fd42:42:42::/64") == "fd42:42:42::100"
    assert ipv6_for("10.8.0.15", "10.8.0.0/22", None) is None


def test_render_config() -> None:
    cfg = render_client_config(
        private_key=None, address4="10.8.0.15", address6="fd42:42:42::f", dns="1.1.1.1, 2606:4700:4700::1111",
        mtu=1280, server_public_key="S" * 43 + "=", endpoint_host="1.2.3.4", endpoint_port=51820,
    )  # fmt: skip
    assert cfg.splitlines() == [
        "[Interface]",
        "PrivateKey = __CLIENT__",
        "Address = 10.8.0.15/32, fd42:42:42::f/128",
        "DNS = 1.1.1.1, 2606:4700:4700::1111",
        "MTU = 1280",
        "",
        "[Peer]",
        f"PublicKey = {'S' * 43}=",
        "Endpoint = 1.2.3.4:51820",
        "AllowedIPs = 0.0.0.0/0, ::/0",
        "PersistentKeepalive = 25",
    ]
    v4_only = render_client_config(
        private_key="PRIV", address4="10.8.0.2", address6=None, dns="1.1.1.1, 2606:4700:4700::1111",
        mtu=1420, server_public_key="k", endpoint_host="2001:db8::1", endpoint_port=51820,
    )  # fmt: skip
    assert "Address = 10.8.0.2/32\n" in v4_only and "DNS = 1.1.1.1\n" in v4_only
    assert "AllowedIPs = 0.0.0.0/0, ::/0" in v4_only  # IPv6 still captured -> no leak
    assert "Endpoint = [2001:db8::1]:51820" in v4_only and "PrivateKey = PRIV" in v4_only


def test_log_redaction() -> None:
    event = {
        "event": "x",
        "device_token": "abc",
        "nested": {"private_key": "k", "ok": 1, "list": [{"password": "p"}]},
        "Authorization": "Device abc",
        "config": "[Interface]...",
        "purchase_token": "t",
    }
    out = redact_processor(None, "info", event)
    assert out["device_token"] == REDACTED and out["Authorization"] == REDACTED and out["config"] == REDACTED
    assert out["purchase_token"] == REDACTED
    assert out["nested"] == {"private_key": REDACTED, "ok": 1, "list": [{"password": REDACTED}]}


def test_versions() -> None:
    assert parse_version("1.2.3+45") == (1, 2, 3)
    assert parse_version("2.0") == (2, 0, 0)
    assert parse_version("1.10.0 (77)") == (1, 10, 0)
    assert is_version_supported("1.10.0", "1.9.9") and not is_version_supported("1.2.9", "1.3.0")


def test_ip_allowlist() -> None:
    assert ip_allowed("1.2.3.4", [])
    assert ip_allowed("10.1.2.3", ["10.0.0.0/8"]) and not ip_allowed("11.1.2.3", ["10.0.0.0/8", "bad"])
    assert not ip_allowed(None, ["10.0.0.0/8"]) and not ip_allowed("nope", ["10.0.0.0/8"])


def test_production_settings_fail_fast() -> None:
    with pytest.raises(ValueError, match="Invalid production configuration"):
        Settings(env="production", _env_file=None)  # type: ignore[call-arg]
    from cryptography.fernet import Fernet

    good = Settings(
        env="production", _env_file=None, fernet_key=Fernet.generate_key().decode(), admin_jwt_secret="s" * 64,  # type: ignore[call-arg]
        cron_secret="c" * 32, ip_hash_secret="i" * 32, redis_url="redis://r:6379/0",
        database_url="postgresql+asyncpg://vpn:strong@db/vpn",
    )  # fmt: skip
    assert good.is_production and not good.show_docs


def test_settings_helpers() -> None:
    s = Settings(_env_file=None, cors_origins="https://a.com, https://b.com", deploy_target="vercel", redis_url="")  # type: ignore[call-arg]
    assert s.cors_origin_list == ["https://a.com", "https://b.com"]
    assert s.is_serverless and not s.rate_limiting_active


async def test_memory_cache() -> None:
    c = MemoryCache()
    await c.set_json("k", {"a": 1}, 60)
    assert await c.get_json("k") == {"a": 1}
    assert await c.incr("n", 60) == 1 and await c.incr("n", 60) == 2
    assert await c.set_if_absent("x", "1", 60) and not await c.set_if_absent("x", "1", 60)
    assert await c.pop("x") == "1" and await c.pop("x") is None
    await c.set_json("old", 1, -1)
    assert await c.get_json("old") is None
    await c.delete("k")
    assert await c.get_json("k") is None and await c.ping()
    await c.close()


async def test_redis_cache_against_fake(monkeypatch: Any) -> None:
    """RedisCache delegates to redis-py; exercise it against an in-process fake."""
    from app.core.cache import RedisCache

    class FakePipe:
        def __init__(self, store: dict[str, Any]) -> None:
            self.store, self.ops = store, []

        async def __aenter__(self) -> "FakePipe":
            return self

        async def __aexit__(self, *a: Any) -> None:
            return None

        def incr(self, key: str) -> None:
            self.ops.append(key)

        def expire(self, *a: Any, **k: Any) -> None:
            pass

        async def execute(self) -> list[Any]:
            key = self.ops[0]
            self.store[key] = int(self.store.get(key, 0)) + 1
            return [self.store[key], True]

    class FakeRedis:
        def __init__(self) -> None:
            self.store: dict[str, Any] = {}

        async def get(self, k: str) -> Any:
            return self.store.get(k)

        async def set(self, k: str, v: Any, ex: int | None = None, nx: bool = False) -> bool:
            if nx and k in self.store:
                return False
            self.store[k] = v
            return True

        async def delete(self, *keys: str) -> None:
            for k in keys:
                self.store.pop(k, None)

        async def getdel(self, k: str) -> Any:
            return self.store.pop(k, None)

        def pipeline(self, transaction: bool = True) -> FakePipe:
            return FakePipe(self.store)

        async def ping(self) -> bool:
            return True

        async def aclose(self) -> None:
            pass

    cache = RedisCache("redis://localhost:6379/0")
    cache.redis = FakeRedis()  # type: ignore[assignment]
    await cache.set_json("a", [1], 10)
    assert await cache.get_json("a") == [1] and await cache.get_json("missing") is None
    assert await cache.incr("n", 10) == 1
    assert await cache.set_if_absent("s", "1", 10) and not await cache.set_if_absent("s", "1", 10)
    assert await cache.pop("s") == "1" and await cache.pop("s") is None
    await cache.delete("a")
    await cache.delete()
    assert await cache.ping()
    await cache.close()


@pytest.mark.skipif(not __import__("os").environ.get("TEST_REDIS_URL"), reason="TEST_REDIS_URL not set")
async def test_redis_cache_real_server() -> None:
    import os
    import uuid

    from app.core.cache import RedisCache

    cache = RedisCache(os.environ["TEST_REDIS_URL"])
    key = f"test:{uuid.uuid4().hex}"
    await cache.set_json(key, {"a": 1}, 10)
    assert await cache.get_json(key) == {"a": 1}
    assert await cache.incr(key + ":n", 10) == 1
    assert await cache.set_if_absent(key + ":s", "1", 10) and await cache.pop(key + ":s") == "1"
    await cache.delete(key, key + ":n")
    assert await cache.ping()
    await cache.close()


def test_sentry_scrubber() -> None:
    from app.core.logging import scrub_sentry_event

    event = {
        "request": {"url": "/x", "data": {"x": 1}, "headers": {"Authorization": "Device t"}},
        "extra": {"token": "t"},
    }
    out = scrub_sentry_event(event, {})
    assert out["request"] == {"url": "/x"} and out["extra"] == {"token": REDACTED}
