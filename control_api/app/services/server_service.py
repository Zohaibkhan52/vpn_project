"""Server listing, recommendation, admin CRUD, health and DB↔node reconciliation."""

from __future__ import annotations

import ipaddress
import uuid
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

import structlog
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.cache import Cache
from app.core.config import Settings, get_settings
from app.core.exceptions import AppError, ErrorCode, not_found
from app.core.security import decrypt_secret, encrypt_secret, is_valid_wg_key
from app.models import Server
from app.models.enums import AttestationStatus, ServerStatus
from app.repositories import AuditRepository, PeerRepository, ServerRepository
from app.schemas.server import ServerCreate, ServerUpdate, SyncResult
from app.services.entitlement_service import TierInfo
from app.services.node_client import NodeClient, NodeError

log = structlog.get_logger(__name__)
SERVER_LIST_KEY = "servers:list:v1"
SERVER_LIST_TTL = 30

NodeClientFactory = Callable[[Server], NodeClient]


def default_node_client(server: Server) -> NodeClient:
    """Build a NodeClient for a server row."""
    return NodeClient(server.agent_url, decrypt_secret(server.agent_api_key_encrypted))


class ServerService:
    """Server-related business logic."""

    def __init__(
        self,
        session: AsyncSession,
        cache: Cache,
        settings: Settings | None = None,
        node_factory: NodeClientFactory = default_node_client,
    ) -> None:
        self.session = session
        self.cache = cache
        self.settings = settings or get_settings()
        self.servers = ServerRepository(session)
        self.peers = PeerRepository(session)
        self.audit = AuditRepository(session)
        self.node_factory = node_factory

    # ------------------------------------------------------------------ app
    async def _online_snapshot(self) -> list[dict[str, Any]]:
        cached = await self.cache.get_json(SERVER_LIST_KEY)
        if cached is not None:
            return list(cached)
        rows = [
            {
                "id": str(s.id),
                "name": s.name,
                "country_code": s.country_code,
                "city": s.city,
                "load": s.load_percent,
                "is_premium": s.is_premium,
            }
            for s in await self.servers.list_online()
        ]
        await self.cache.set_json(SERVER_LIST_KEY, rows, SERVER_LIST_TTL)
        return rows

    async def invalidate_cache(self) -> None:
        """Drop the cached server list."""
        await self.cache.delete(SERVER_LIST_KEY)

    def _unlocked_ids(self, rows: list[dict[str, Any]], info: TierInfo, attestation: AttestationStatus) -> set[str]:
        allowed = [r for r in rows if info.allows_premium_servers or not r["is_premium"]]
        if not info.is_premium and not self.settings.free_tier_enabled:
            return set()
        limit = self.settings.unverified_max_free_servers
        if not info.is_premium and attestation != AttestationStatus.VERIFIED and limit > 0:
            allowed = sorted(allowed, key=lambda r: r["load"])[:limit]
        return {r["id"] for r in allowed}

    async def list_for_device(self, info: TierInfo, attestation: AttestationStatus) -> list[dict[str, Any]]:
        """Online servers with `locked` computed for this device."""
        rows = await self._online_snapshot()
        unlocked = self._unlocked_ids(rows, info, attestation)
        return [{**r, "locked": r["id"] not in unlocked} for r in rows]

    async def recommended(self, info: TierInfo, attestation: AttestationStatus) -> Server:
        """Lowest-load server this device may use that is not full."""
        rows = await self.list_for_device(info, attestation)
        candidates = sorted((r for r in rows if not r["locked"] and r["load"] < 100), key=lambda r: r["load"])
        if not candidates:
            if any(not r["locked"] for r in rows):
                raise AppError(ErrorCode.SERVER_FULL, "All servers are full, try again later", 503)
            raise AppError(ErrorCode.SERVER_UNAVAILABLE, "No server available", 503)
        server = await self.servers.get(uuid.UUID(candidates[0]["id"]))
        if server is None:
            raise AppError(ErrorCode.SERVER_UNAVAILABLE, "No server available", 503)
        return server

    async def is_unlocked(self, server: Server, info: TierInfo, attestation: AttestationStatus) -> bool:
        """Whether a specific server is usable by this device."""
        rows = await self._online_snapshot()
        return str(server.id) in self._unlocked_ids(rows, info, attestation)

    # ---------------------------------------------------------------- admin
    async def create(self, data: ServerCreate, actor_id: uuid.UUID) -> Server:
        """Register a server; fetches public key, port and subnet from the node agent."""
        node = NodeClient(str(data.agent_url), data.agent_api_key)
        try:
            info = await node.info()
        except NodeError as exc:
            raise AppError(ErrorCode.SERVER_UNAVAILABLE, "Node agent unreachable", 502) from exc
        public_key = str(info.get("public_key", ""))
        if not is_valid_wg_key(public_key):
            raise AppError(ErrorCode.VALIDATION_ERROR, "Node returned an invalid public key", 502)
        subnet = str(ipaddress.ip_network(str(info["subnet"]), strict=False))
        subnet6 = data.ipv6_subnet or info.get("subnet6") or None
        server = Server(
            name=data.name,
            country_code=data.country_code,
            city=data.city,
            hostname=data.hostname,
            public_ip=data.public_ip,
            wg_port=int(info.get("listen_port", 51820)),
            wg_public_key=public_key,
            subnet=subnet,
            ipv6_subnet=str(ipaddress.ip_network(subnet6, strict=False)) if subnet6 else None,
            dns=data.dns or self.settings.wg_default_dns,
            mtu=data.mtu,
            agent_url=str(data.agent_url).rstrip("/"),
            agent_api_key_encrypted=encrypt_secret(data.agent_api_key),
            is_active=data.is_active,
            is_premium=data.is_premium,
            capacity=data.capacity,
            status=ServerStatus.ONLINE,
            last_health_at=datetime.now(UTC),
        )
        await self.servers.add(server)
        await self.audit.add("server.create", actor_admin_id=actor_id, target_type="server", target_id=str(server.id))
        await self.session.commit()
        await self.invalidate_cache()
        return server

    async def list_all(self) -> list[Server]:
        """All servers (admin)."""
        return list(await self.servers.list_all())

    async def get(self, server_id: uuid.UUID) -> Server:
        """Server or 404."""
        server = await self.servers.get(server_id)
        if server is None:
            raise not_found("Server")
        return server

    async def update(self, server_id: uuid.UUID, data: ServerUpdate, actor_id: uuid.UUID) -> Server:
        """Partial update."""
        server = await self.get(server_id)
        changes = data.model_dump(exclude_unset=True)
        if "agent_api_key" in changes:
            server.agent_api_key_encrypted = encrypt_secret(changes.pop("agent_api_key"))
        if "agent_url" in changes and changes["agent_url"] is not None:
            changes["agent_url"] = str(changes["agent_url"]).rstrip("/")
        for key, value in changes.items():
            setattr(server, key, value)
        await self.audit.add(
            "server.update",
            actor_admin_id=actor_id,
            target_type="server",
            target_id=str(server.id),
            meta={"fields": sorted(data.model_dump(exclude_unset=True).keys())},
        )
        await self.session.commit()
        await self.invalidate_cache()
        return server

    async def delete(self, server_id: uuid.UUID, actor_id: uuid.UUID) -> None:
        """Delete a server and (best effort) remove its peers from the node."""
        server = await self.get(server_id)
        node = self.node_factory(server)
        for peer in await self.peers.list_active_for_server(server.id):
            try:
                await node.remove_peer(peer.public_key)
            except NodeError:
                log.warning("server_delete_peer_cleanup_failed", server_id=str(server.id))
                break
        await self.audit.add("server.delete", actor_admin_id=actor_id, target_type="server", target_id=str(server.id))
        await self.servers.delete(server)
        await self.session.commit()
        await self.invalidate_cache()

    # --------------------------------------------------------------- health
    async def check_health(self) -> dict[str, str]:
        """Probe every enabled server; offline after N consecutive failures."""
        result: dict[str, str] = {}
        for server in await self.servers.list_enabled():
            try:
                health = await self.node_factory(server).health()
                ok = bool(health.get("wireguard_up", False))
            except NodeError:
                ok, health = False, {}
            now = datetime.now(UTC)
            if ok:
                server.health_failures = 0
                server.last_health_at = now
                server.current_load = int(health.get("peer_count", server.current_load))
                if server.status != ServerStatus.MAINTENANCE:
                    server.status = ServerStatus.ONLINE
            else:
                server.health_failures += 1
                if (
                    server.health_failures >= self.settings.node_offline_after_failures
                    and server.status != ServerStatus.MAINTENANCE
                ):
                    server.status = ServerStatus.OFFLINE
            result[str(server.id)] = server.status.value
        await self.session.commit()
        await self.invalidate_cache()
        return result

    async def reconcile(self, server: Server) -> SyncResult:
        """Make the node match the DB: add missing active peers, remove unknown peers."""
        node = self.node_factory(server)
        try:
            node_peers = {p.public_key: p for p in await node.list_peers()}
        except NodeError as exc:
            raise AppError(ErrorCode.SERVER_UNAVAILABLE, "Node agent unreachable", 503) from exc
        db_peers = {p.public_key: p for p in await self.peers.list_active_for_server(server.id)}
        added = removed = 0
        for key, peer in db_peers.items():
            if key not in node_peers:
                await node.add_peer(key, peer.assigned_ip, peer.assigned_ip6)
                added += 1
        for key in node_peers:
            if key not in db_peers:
                await node.remove_peer(key)
                removed += 1
        server.current_load = len(db_peers)
        await self.session.commit()
        log.info("reconcile", server_id=str(server.id), added=added, removed=removed)
        return SyncResult(added=added, removed=removed, node_peers=len(node_peers), db_peers=len(db_peers))
