"""Connect / disconnect / revoke: the core VPN flow."""

from __future__ import annotations

import uuid
from collections.abc import Iterable
from datetime import UTC, datetime, timedelta

import structlog
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.cache import Cache
from app.core.config import Settings, get_settings
from app.core.exceptions import AppError, ErrorCode, not_found
from app.core.security import decrypt_secret, encrypt_secret, generate_wg_keypair
from app.models import Device, Peer, Server
from app.models.enums import ServerStatus
from app.repositories import DeviceRepository, PeerRepository, ServerRepository
from app.schemas.vpn import ConnectRequest, ConnectResponse, ServerRef
from app.services.entitlement_service import EntitlementService, TierInfo
from app.services.ip_allocator import SubnetExhaustedError, allocate_ip, ipv6_for, server_ip_lock
from app.services.node_client import NodeError
from app.services.server_service import NodeClientFactory, ServerService, default_node_client
from app.services.wg_config import render_client_config

log = structlog.get_logger(__name__)


class PeerService:
    """Peer lifecycle on DB + node."""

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
        self.node_factory = node_factory
        self.peers = PeerRepository(session)
        self.servers = ServerRepository(session)
        self.devices = DeviceRepository(session)
        self.entitlements = EntitlementService(session, self.settings)
        self.server_service = ServerService(session, cache, self.settings, node_factory)

    # ------------------------------------------------------------- connect
    async def connect(self, device_id: uuid.UUID, req: ConnectRequest, *, _retry: bool = True) -> ConnectResponse:
        """Validate access, find or create the peer, push it to the node and return the config."""
        device = await self.devices.get(device_id)
        if device is None:
            raise AppError(ErrorCode.DEVICE_NOT_REGISTERED, "Device not registered", 401)
        if device.is_banned:
            raise AppError(ErrorCode.DEVICE_BANNED, "This device has been blocked", 403)

        info = await self.entitlements.refresh_tier(device)
        await self.entitlements.check_free_limits(device.id, info)

        if self.settings.client_generated_keys and not req.client_public_key:
            raise AppError(ErrorCode.VALIDATION_ERROR, "client_public_key is required", 422)

        server = await self._resolve_server(req, info, device)
        now = datetime.now(UTC)
        session_expires_at = (
            now + timedelta(minutes=info.session_minutes) if info.session_minutes and not info.is_premium else None
        )
        try:
            peer, private_key = await self._find_or_create_peer(device, server, req, info, session_expires_at, now)
        except IntegrityError:
            # A concurrent connect for the same device/server won the race: retry once and reuse it.
            await self.session.rollback()
            if not _retry:
                raise AppError(ErrorCode.CONFLICT, "Concurrent connect, retry", 409) from None
            return await self.connect(device_id, req, _retry=False)

        config = render_client_config(
            private_key=private_key,
            address4=peer.assigned_ip,
            address6=peer.assigned_ip6,
            dns=server.dns,
            mtu=server.mtu or self.settings.wg_default_mtu,
            server_public_key=server.wg_public_key,
            endpoint_host=server.public_ip,
            endpoint_port=server.wg_port,
        )
        log.info("vpn_connect", device_id=str(device.id), server_id=str(server.id), tier=info.tier.value)
        return ConnectResponse(
            peer_id=peer.id,
            server=ServerRef(id=server.id, name=server.name, country_code=server.country_code),
            session_expires_at=peer.session_expires_at,
            config=config,
        )

    async def _resolve_server(self, req: ConnectRequest, info: TierInfo, device: Device) -> Server:
        if not isinstance(req.server_id, uuid.UUID):  # "auto"
            return await self.server_service.recommended(info, device.attestation_status)
        server = await self.servers.get(req.server_id)
        if server is None or not server.is_active:
            raise not_found("Server")
        if server.status != ServerStatus.ONLINE:
            raise AppError(ErrorCode.SERVER_UNAVAILABLE, "Server is currently unavailable", 503)
        if server.is_premium and not info.allows_premium_servers:
            raise AppError(ErrorCode.PREMIUM_REQUIRED, "This server requires a subscription", 402)
        if not await self.server_service.is_unlocked(server, info, device.attestation_status):
            raise AppError(ErrorCode.PREMIUM_REQUIRED, "This server requires a subscription", 402)
        return server

    def _speed_cap(self, info: TierInfo) -> int | None:
        return None if info.is_premium else info.speed_limit_mbps

    async def _find_or_create_peer(
        self,
        device: Device,
        server: Server,
        req: ConnectRequest,
        info: TierInfo,
        session_expires_at: datetime | None,
        now: datetime,
    ) -> tuple[Peer, str | None]:
        node = self.node_factory(server)
        existing = await self.peers.get_active(device.id, server.id)
        if existing is not None:
            old_key = existing.public_key
            private_key: str | None = None
            if self.settings.client_generated_keys:
                assert req.client_public_key is not None
                existing.public_key = req.client_public_key
                existing.private_key_encrypted = None
            elif existing.private_key_encrypted:
                private_key = decrypt_secret(existing.private_key_encrypted)
            else:  # mode switched from client keys to server keys: issue a server keypair
                private_key, existing.public_key = generate_wg_keypair()
                existing.private_key_encrypted = encrypt_secret(private_key)
            existing.session_expires_at = session_expires_at
            existing.last_connected_at = now
            await self.session.flush()
            try:
                if old_key != existing.public_key:
                    await node.remove_peer(old_key)
                await node.add_peer(
                    existing.public_key, existing.assigned_ip, existing.assigned_ip6, self._speed_cap(info)
                )
            except NodeError as exc:
                await self.session.rollback()
                raise AppError(ErrorCode.SERVER_UNAVAILABLE, "Server is currently unavailable", 503) from exc
            await self.devices.add_usage(device.id, now.date(), connections=1)
            await self.session.commit()
            return existing, private_key

        await self._enforce_peer_cap(device.id)
        if await self.peers.count_active_for_server(server.id) >= server.capacity:
            raise AppError(ErrorCode.SERVER_FULL, "This server is full, pick another one", 503)

        async with server_ip_lock(self.session, server.id):
            try:
                ip4 = await allocate_ip(self.session, server.id, server.subnet)
            except SubnetExhaustedError as exc:
                raise AppError(ErrorCode.SERVER_FULL, "This server is full, pick another one", 503) from exc
            if self.settings.client_generated_keys:
                assert req.client_public_key is not None
                public_key, private_key, private_enc = req.client_public_key, None, None
            else:
                private_key, public_key = generate_wg_keypair()
                private_enc = encrypt_secret(private_key)
            peer = Peer(
                device_id=device.id,
                server_id=server.id,
                public_key=public_key,
                private_key_encrypted=private_enc,
                assigned_ip=ip4,
                assigned_ip6=ipv6_for(ip4, server.subnet, server.ipv6_subnet),
                is_active=True,
                last_connected_at=now,
                session_expires_at=session_expires_at,
            )
            await self.peers.add(peer)
            try:
                await node.add_peer(public_key, ip4, peer.assigned_ip6, self._speed_cap(info))
            except NodeError as exc:
                await self.session.rollback()
                raise AppError(ErrorCode.SERVER_UNAVAILABLE, "Server is currently unavailable", 503) from exc
            await self.devices.add_usage(device.id, now.date(), connections=1)
            server.current_load += 1
            await self.session.commit()
        await self.server_service.invalidate_cache()
        return peer, private_key

    async def _enforce_peer_cap(self, device_id: uuid.UUID) -> None:
        """Keep at most MAX_ACTIVE_PEERS_PER_DEVICE - 1 peers before adding one (evict least recent)."""
        active = list(await self.peers.list_active_for_device(device_id))
        limit = self.settings.max_active_peers_per_device
        if len(active) < limit:
            return
        epoch = datetime.min.replace(tzinfo=UTC)
        active.sort(key=lambda p: p.last_connected_at or p.created_at or epoch)
        for peer in active[: len(active) - limit + 1]:
            await self._revoke(peer)
        await self.session.flush()

    # ------------------------------------------------------- disconnect/revoke
    async def disconnect(self, device_id: uuid.UUID, peer_id: uuid.UUID | None) -> None:
        """End the session. Free-tier peers are kept until the session job removes them (fast reconnect)."""
        peers = await self.peers.list_active_for_device(device_id)
        now = datetime.now(UTC)
        for peer in peers:
            if peer_id and peer.id != peer_id:
                continue
            if peer.session_expires_at is not None and peer.session_expires_at > now:
                peer.session_expires_at = now
        await self.session.commit()

    async def revoke_owned(self, device_id: uuid.UUID, peer_id: uuid.UUID) -> None:
        """Revoke a peer that belongs to the calling device (404 otherwise)."""
        peer = await self.peers.get(peer_id)
        if peer is None or peer.device_id != device_id or not peer.is_active:
            raise not_found("Peer")
        await self._revoke(peer)
        await self.session.commit()
        await self.server_service.invalidate_cache()

    async def _revoke(self, peer: Peer, *, node_call: bool = True) -> None:
        """Remove from node (best effort; reconcile cleans up leftovers) and mark revoked in DB."""
        if node_call:
            try:
                await self.node_factory(peer.server).remove_peer(peer.public_key)
            except NodeError:
                log.warning("peer_node_remove_failed", peer_id=str(peer.id), server_id=str(peer.server_id))
        peer.is_active = False
        peer.revoked_at = datetime.now(UTC)
        peer.session_expires_at = None
        if peer.server.current_load > 0:
            peer.server.current_load -= 1

    async def revoke_peers(self, peers: Iterable[Peer]) -> int:
        """Revoke several peers and commit; returns the count."""
        count = 0
        for peer in peers:
            await self._revoke(peer)
            count += 1
        await self.session.commit()
        if count:
            await self.server_service.invalidate_cache()
        return count

    async def revoke_all_for_device(self, device_id: uuid.UUID) -> int:
        """Revoke every active peer of a device."""
        return await self.revoke_peers(await self.peers.list_active_for_device(device_id))

    async def revoke_premium_for_devices(self, device_ids: Iterable[uuid.UUID]) -> int:
        """Revoke active peers on premium servers for devices that are no longer premium."""
        to_revoke: list[Peer] = []
        for device_id in device_ids:
            info = await self.entitlements.resolve(device_id)
            if info.allows_premium_servers:
                continue
            to_revoke.extend(p for p in await self.peers.list_active_for_device(device_id) if p.server.is_premium)
        return await self.revoke_peers(to_revoke)
