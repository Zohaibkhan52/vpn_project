"""Shared fixtures. Uses SQLite by default; set TEST_DATABASE_URL to run against Postgres."""

from __future__ import annotations

import os
import tempfile
import uuid
from collections.abc import AsyncIterator, Iterator
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

from cryptography.fernet import Fernet

_TMP = tempfile.mkdtemp(prefix="vpn-tests-")
os.environ.update(
    {
        "ENV": "test",
        "REDIS_URL": "",
        "FERNET_KEY": Fernet.generate_key().decode(),
        "ADMIN_JWT_SECRET": "x" * 64,
        "IP_HASH_SECRET": "test-ip-secret",
        "CRON_SECRET": "test-cron-secret",
        "ATTESTATION_MODE": "log",
        "CLIENT_GENERATED_KEYS": "true",
        "FREE_SESSION_MINUTES": "60",
        "FREE_DAILY_DATA_MB": "0",
        "FREE_SPEED_LIMIT_MBPS": "0",
        "MIN_SUPPORTED_APP_VERSION": "1.0.0",
        "GOOGLE_PLAY_PACKAGE_NAME": "com.example.vpn",
        "APPLE_BUNDLE_ID": "com.example.vpn",
        "DATABASE_URL": os.environ.get("TEST_DATABASE_URL", f"sqlite+aiosqlite:///{_TMP}/placeholder.db"),
        "NODE_RETRIES": "0",
    }
)

import httpx  # noqa: E402
import pyotp  # noqa: E402
import pytest  # noqa: E402
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine  # noqa: E402
from sqlalchemy.pool import NullPool  # noqa: E402

from app.api.deps import apple_billing_dep, google_billing_dep, node_factory_dep  # noqa: E402
from app.core.cache import MemoryCache, set_cache  # noqa: E402
from app.core.config import get_settings  # noqa: E402
from app.core.rate_limit import limiter  # noqa: E402
from app.core.security import encrypt_secret, generate_wg_keypair  # noqa: E402
from app.db.session import configure_engine, get_session_factory  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Base, Plan, Server  # noqa: E402
from app.models.enums import EntitlementStatus, ServerStatus, Store  # noqa: E402
from app.services.node_client import NodeError, NodePeerStat  # noqa: E402
from app.services.store_billing import StoreNotification, StorePurchase, StoreVerificationError  # noqa: E402


# --------------------------------------------------------------------------- fakes
@dataclass
class FakeNodePeer:
    allowed_ip: str
    allowed_ip6: str | None
    rate: int | None
    rx: int = 0
    tx: int = 0
    handshake: int = 0


@dataclass
class FakeNodes:
    """In-memory stand-in for every node agent, keyed by agent URL."""

    peers: dict[str, dict[str, FakeNodePeer]] = field(default_factory=dict)
    failing: set[str] = field(default_factory=set)
    calls: list[tuple[str, str, str]] = field(default_factory=list)

    def factory(self, server: Server) -> FakeNodeClient:
        return FakeNodeClient(self, server.agent_url)


class FakeNodeClient:
    def __init__(self, nodes: FakeNodes, url: str) -> None:
        self.nodes, self.url = nodes, url

    def _check(self) -> dict[str, FakeNodePeer]:
        if self.url in self.nodes.failing:
            raise NodeError("node down")
        return self.nodes.peers.setdefault(self.url, {})

    async def health(self) -> dict[str, Any]:
        return {"wireguard_up": True, "peer_count": len(self._check())}

    async def info(self) -> dict[str, Any]:
        self._check()
        return {"public_key": generate_wg_keypair()[1], "listen_port": 51820, "subnet": "10.8.0.0/24"}

    async def add_peer(
        self, public_key: str, allowed_ip: str, allowed_ip6: str | None = None, rate: int | None = None
    ) -> None:
        self._check()[public_key] = FakeNodePeer(allowed_ip, allowed_ip6, rate)
        self.nodes.calls.append(("add", self.url, public_key))

    async def remove_peer(self, public_key: str) -> None:
        self._check().pop(public_key, None)
        self.nodes.calls.append(("remove", self.url, public_key))

    async def list_peers(self) -> list[NodePeerStat]:
        return [NodePeerStat(k, [f"{p.allowed_ip}/32"], p.handshake, p.rx, p.tx) for k, p in self._check().items()]


class FakeGoogle:
    def __init__(self) -> None:
        self.subs: dict[str, StorePurchase] = {}
        self.acknowledged: list[str] = []
        self.push_ok = True

    def set(
        self,
        token: str,
        product: str = "vpn_monthly",
        status: EntitlementStatus = EntitlementStatus.ACTIVE,
        days: int = 30,
        linked: str | None = None,
        ack: bool = True,
    ) -> None:
        self.subs[token] = StorePurchase(
            store=Store.GOOGLE_PLAY,
            product_id=product,
            status=status,
            expires_at=datetime.now(UTC) + timedelta(days=days),
            auto_renew=True,
            purchase_token=token,
            linked_purchase_token=linked,
            needs_acknowledgement=ack,
        )

    async def get_subscription(self, purchase_token: str) -> StorePurchase:
        if purchase_token not in self.subs:
            raise StoreVerificationError("unknown token")
        return self.subs[purchase_token]

    async def acknowledge(self, product_id: str, purchase_token: str) -> None:
        self.acknowledged.append(purchase_token)

    async def verify_push(self, authorization: str | None) -> None:
        if not self.push_ok or authorization != "Bearer good":
            raise StoreVerificationError("bad push")


class FakeApple:
    def __init__(self) -> None:
        self.tx: dict[str, StorePurchase] = {}
        self.notes: dict[str, StoreNotification] = {}

    def set(
        self, jws: str, original: str, status: EntitlementStatus = EntitlementStatus.ACTIVE, days: int = 30
    ) -> None:
        self.tx[jws] = StorePurchase(
            store=Store.APP_STORE,
            product_id="vpn.monthly",
            status=status,
            expires_at=datetime.now(UTC) + timedelta(days=days),
            auto_renew=True,
            original_transaction_id=original,
        )

    async def verify_transaction(self, signed_transaction: str) -> StorePurchase:
        if signed_transaction not in self.tx:
            raise StoreVerificationError("bad jws")
        return self.tx[signed_transaction]

    async def parse_notification(self, signed_payload: str) -> StoreNotification:
        if signed_payload not in self.notes:
            raise StoreVerificationError("bad signature")
        return self.notes[signed_payload]


# ------------------------------------------------------------------------ fixtures
@pytest.fixture
def settings() -> Iterator[Any]:
    """The live settings object; attribute changes are reverted after the test."""
    s = get_settings()
    snapshot = s.model_dump()
    yield s
    for key, value in snapshot.items():
        object.__setattr__(s, key, value)


@pytest.fixture
async def engine(tmp_path: Any) -> AsyncIterator[Any]:
    url = os.environ.get("TEST_DATABASE_URL") or f"sqlite+aiosqlite:///{tmp_path}/test.db"
    eng = create_async_engine(url, poolclass=NullPool)
    async with eng.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)
    configure_engine(eng)
    yield eng
    async with eng.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
    await eng.dispose()


@pytest.fixture
async def db(engine: Any) -> AsyncIterator[AsyncSession]:
    async with get_session_factory()() as session:
        yield session


@pytest.fixture
def cache() -> Iterator[MemoryCache]:
    c = MemoryCache()
    set_cache(c)
    yield c
    set_cache(None)


@pytest.fixture
def nodes() -> FakeNodes:
    return FakeNodes()


@pytest.fixture
def google() -> FakeGoogle:
    return FakeGoogle()


@pytest.fixture
def apple() -> FakeApple:
    return FakeApple()


@pytest.fixture
async def client(engine: Any, cache: MemoryCache, nodes: FakeNodes, google: FakeGoogle, apple: FakeApple,
                 settings: Any) -> AsyncIterator[httpx.AsyncClient]:  # fmt: skip
    app.dependency_overrides[node_factory_dep] = lambda: nodes.factory
    app.dependency_overrides[google_billing_dep] = lambda: google
    app.dependency_overrides[apple_billing_dep] = lambda: apple
    limiter.reset()
    limiter.enabled = False
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        yield c
    app.dependency_overrides.clear()
    limiter.enabled = True


@pytest.fixture
async def plans(db: AsyncSession) -> dict[str, Plan]:
    rows = {
        "free": Plan(code="free", name="Free", max_devices=1, allows_premium_servers=False),
        "monthly": Plan(
            code="monthly",
            name="Monthly",
            max_devices=2,
            allows_premium_servers=True,
            store_product_id_android="vpn_monthly",
            store_product_id_ios="vpn.monthly",
        ),
        "yearly": Plan(
            code="yearly",
            name="Yearly",
            max_devices=5,
            allows_premium_servers=True,
            store_product_id_android="vpn_yearly",
            store_product_id_ios="vpn.yearly",
        ),
    }
    db.add_all(rows.values())
    await db.commit()
    return rows


@pytest.fixture
def make_server(db: AsyncSession) -> Any:
    async def _make(name: str = "Germany 1", *, premium: bool = False, capacity: int = 100,
                    status: ServerStatus = ServerStatus.ONLINE, subnet: str = "10.8.0.0/24",
                    ipv6: str | None = "fd42:42:42::/64", country: str = "DE") -> Server:  # fmt: skip
        server = Server(
            name=name,
            country_code=country,
            city="Frankfurt",
            hostname=f"{uuid.uuid4().hex[:8]}.example.com",
            public_ip="203.0.113.10",
            wg_port=51820,
            wg_public_key=generate_wg_keypair()[1],
            subnet=subnet,
            ipv6_subnet=ipv6,
            dns="1.1.1.1, 2606:4700:4700::1111",
            agent_url=f"https://{uuid.uuid4().hex[:8]}.agent:8443",
            agent_api_key_encrypted=encrypt_secret("k" * 40),
            is_premium=premium,
            capacity=capacity,
            status=status,
        )
        db.add(server)
        await db.commit()
        return server

    return _make


@pytest.fixture
def register(client: httpx.AsyncClient) -> Any:
    async def _register(platform: str = "android", **extra: Any) -> dict[str, Any]:
        body = {"install_id": str(uuid.uuid4()), "platform": platform, "app_version": "1.2.0", "os_version": "14"}
        body.update(extra)
        resp = await client.post("/api/v1/devices/register", json=body)
        assert resp.status_code == 201, resp.text
        data = resp.json()
        data["install_id"] = body["install_id"]
        data["headers"] = {"Authorization": f"Device {data['device_token']}"}
        return data

    return _register


@pytest.fixture
def client_key() -> Any:
    return lambda: generate_wg_keypair()[1]


@pytest.fixture
async def admin_tokens(client: httpx.AsyncClient, db: AsyncSession, cache: MemoryCache) -> dict[str, Any]:
    from app.services.admin_auth_service import AdminAuthService

    _, uri = await AdminAuthService(db, cache).create_admin("root@example.com", "correct horse battery")
    secret = pyotp.parse_uri(uri).secret
    step1 = await client.post(
        "/api/v1/admin/auth/login", json={"email": "root@example.com", "password": "correct horse battery"}
    )
    assert step1.status_code == 200, step1.text
    step2 = await client.post(
        "/api/v1/admin/auth/login/totp",
        json={"mfa_token": step1.json()["mfa_token"], "totp_code": pyotp.TOTP(secret).now()},
    )
    assert step2.status_code == 200, step2.text
    data = step2.json()
    data["headers"] = {"Authorization": f"Bearer {data['access_token']}"}
    data["secret"] = secret
    return data
