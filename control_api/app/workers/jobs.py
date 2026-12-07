"""Scheduled jobs. Shared by the ARQ worker (Docker) and `/internal/cron/{job}` (Vercel)."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta
from typing import Any

import structlog
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.cache import Cache
from app.core.config import get_settings
from app.models.enums import ServerStatus
from app.repositories import DeviceRepository, PeerRepository, ServerRepository
from app.services.entitlement_service import EntitlementService
from app.services.node_client import NodeError
from app.services.peer_service import PeerService
from app.services.server_service import NodeClientFactory, ServerService, default_node_client

log = structlog.get_logger("jobs")
SessionFactory = async_sessionmaker[AsyncSession]
JobFn = Callable[..., Awaitable[dict[str, Any]]]


async def node_health(sf: SessionFactory, cache: Cache, nf: NodeClientFactory = default_node_client) -> dict[str, Any]:
    """Every 60 s: probe nodes, update status/load (offline after 3 failures)."""
    async with sf() as session:
        statuses = await ServerService(session, cache, node_factory=nf).check_health()
    return {"servers": statuses}


async def node_stats(sf: SessionFactory, cache: Cache, nf: NodeClientFactory = default_node_client) -> dict[str, Any]:
    """Every 5 min: pull peer stats, record daily usage, enforce free daily data caps."""
    settings = get_settings()
    updated = capped = 0
    today = datetime.now(UTC).date()
    async with sf() as session:
        servers = await ServerRepository(session).list_online()
        peers_repo = PeerRepository(session)
        devices = DeviceRepository(session)
        touched_devices: set[Any] = set()
        for server in servers:
            try:
                stats = {s.public_key: s for s in await nf(server).list_peers()}
            except NodeError:
                continue
            for peer in await peers_repo.list_active_for_server(server.id):
                stat = stats.get(peer.public_key)
                if stat is None:
                    continue
                if stat.latest_handshake:
                    peer.last_handshake_at = datetime.fromtimestamp(stat.latest_handshake, tz=UTC)
                # Counters reset when a peer is re-added on the node; treat a decrease as a reset.
                drx = stat.rx_bytes - peer.rx_bytes if stat.rx_bytes >= peer.rx_bytes else stat.rx_bytes
                dtx = stat.tx_bytes - peer.tx_bytes if stat.tx_bytes >= peer.tx_bytes else stat.tx_bytes
                peer.rx_bytes, peer.tx_bytes = stat.rx_bytes, stat.tx_bytes
                if drx + dtx > 0:
                    await devices.add_usage(peer.device_id, today, bytes_used=drx + dtx)
                    touched_devices.add(peer.device_id)
                updated += 1
        await session.commit()

        if settings.free_tier_enabled:
            ents = EntitlementService(session, settings)
            peer_service = PeerService(session, cache, settings, nf)
            for device_id in touched_devices:
                info = await ents.resolve(device_id)
                if info.is_premium or info.daily_data_mb is None:
                    continue
                if await ents.data_used_today_mb(device_id) >= info.daily_data_mb:
                    capped += await peer_service.revoke_all_for_device(device_id)
    return {"peers_updated": updated, "peers_revoked_for_cap": capped}


async def expire_sessions(
    sf: SessionFactory, cache: Cache, nf: NodeClientFactory = default_node_client
) -> dict[str, Any]:
    """Every 5 min: revoke free-tier peers past session_expires_at."""
    async with sf() as session:
        peers = await PeerRepository(session).list_session_expired(datetime.now(UTC))
        revoked = await PeerService(session, cache, node_factory=nf).revoke_peers(peers)
    return {"revoked": revoked}


async def expire_entitlements(
    sf: SessionFactory, cache: Cache, nf: NodeClientFactory = default_node_client
) -> dict[str, Any]:
    """Every 10 min: expire lapsed entitlements, downgrade devices, remove premium-server peers."""
    async with sf() as session:
        ents = EntitlementService(session)
        device_ids = await ents.expire_lapsed()
        await ents.refresh_tiers(device_ids)
        await session.commit()
        revoked = await PeerService(session, cache, node_factory=nf).revoke_premium_for_devices(device_ids)
    return {"devices_downgraded": len(device_ids), "peers_revoked": revoked}


async def daily_cleanup(
    sf: SessionFactory, cache: Cache, nf: NodeClientFactory = default_node_client
) -> dict[str, Any]:
    """Daily: revoke peers idle 7 days; delete devices inactive 180 days (and their peers)."""
    settings = get_settings()
    now = datetime.now(UTC)
    async with sf() as session:
        stale = await PeerRepository(session).list_stale(now - timedelta(days=settings.stale_peer_days))
        peer_service = PeerService(session, cache, settings, nf)
        revoked = await peer_service.revoke_peers(stale)
        devices = DeviceRepository(session)
        deleted = 0
        for device_id in await devices.list_inactive_ids(now - timedelta(days=settings.inactive_device_delete_days)):
            await peer_service.revoke_all_for_device(device_id)
            device = await devices.get(device_id)
            if device is not None:
                await devices.delete(device)
                deleted += 1
        await session.commit()
    return {"stale_peers_revoked": revoked, "devices_deleted": deleted}


async def reconcile_peers(
    sf: SessionFactory, cache: Cache, nf: NodeClientFactory = default_node_client
) -> dict[str, Any]:
    """Hourly / on demand: make every online node match the DB."""
    results: dict[str, Any] = {}
    async with sf() as session:
        service = ServerService(session, cache, node_factory=nf)
        for server in await ServerRepository(session).list_enabled():
            if server.status != ServerStatus.ONLINE:
                continue
            try:
                results[str(server.id)] = (await service.reconcile(server)).model_dump()
            except Exception as exc:
                log.warning("reconcile_failed", server_id=str(server.id), error=type(exc).__name__)
                results[str(server.id)] = {"error": "unreachable"}
    return results


JOBS: dict[str, JobFn] = {
    "node_health": node_health,
    "node_stats": node_stats,
    "expire_sessions": expire_sessions,
    "expire_entitlements": expire_entitlements,
    "daily_cleanup": daily_cleanup,
    "reconcile_peers": reconcile_peers,
}
