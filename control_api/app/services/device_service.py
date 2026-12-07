"""Anonymous device registration, token rotation, deletion and bans."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime

import structlog
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.cache import Cache
from app.core.config import Settings, get_settings
from app.core.exceptions import AppError, ErrorCode, not_found
from app.core.security import generate_token, hash_ip, hash_token
from app.models import Device
from app.models.enums import AttestationStatus, Tier
from app.repositories import AuditRepository, DeviceRepository, EntitlementRepository
from app.schemas.admin import DevicePatch
from app.schemas.device import DeviceLimits, DeviceMeResponse, DeviceRegisterRequest
from app.services.attestation_service import AttestationService
from app.services.entitlement_service import EntitlementService
from app.services.peer_service import PeerService
from app.services.server_service import NodeClientFactory, default_node_client

log = structlog.get_logger(__name__)
AUTH_CACHE_PREFIX = "dev:auth:"
AUTH_CACHE_TTL = 60


def parse_version(version: str) -> tuple[int, ...]:
    """Parse '1.2.3+45' / '1.2.3 (45)' into a comparable tuple (non-numeric parts ignored)."""
    core = version.split("+")[0].split(" ")[0].split("-")[0]
    parts: list[int] = []
    for piece in core.split("."):
        digits = "".join(ch for ch in piece if ch.isdigit())
        parts.append(int(digits) if digits else 0)
    while len(parts) < 3:
        parts.append(0)
    return tuple(parts)


def is_version_supported(version: str, minimum: str) -> bool:
    """True if `version` >= `minimum`."""
    return parse_version(version) >= parse_version(minimum)


@dataclass(slots=True)
class RegisterResult:
    """Outcome of a registration."""

    device: Device
    token: str


async def invalidate_auth_cache(cache: Cache, token_hash: str) -> None:
    """Drop the cached auth lookup for a token hash."""
    await cache.delete(AUTH_CACHE_PREFIX + token_hash)


class DeviceService:
    """Device identity operations."""

    def __init__(
        self,
        session: AsyncSession,
        cache: Cache,
        settings: Settings | None = None,
        attestation: AttestationService | None = None,
        node_factory: NodeClientFactory = default_node_client,
    ) -> None:
        self.session = session
        self.cache = cache
        self.settings = settings or get_settings()
        self.devices = DeviceRepository(session)
        self.audit = AuditRepository(session)
        self.attestation = attestation or AttestationService(cache, self.settings)
        self.node_factory = node_factory

    async def register(self, req: DeviceRegisterRequest, client_ip: str | None, min_version: str) -> RegisterResult:
        """Register a new install, or re-issue a token for a reinstall that passes attestation."""
        if not is_version_supported(req.app_version, min_version):
            raise AppError(ErrorCode.APP_UPDATE_REQUIRED, "Please update the app", 426)

        result = await self.attestation.attest(
            req.platform, req.attestation_token, req.challenge, req.attestation_key_id
        )
        if self.settings.attestation_mode == "enforce" and result.status != AttestationStatus.VERIFIED:
            raise AppError(ErrorCode.ATTESTATION_FAILED, "Device verification failed", 403)

        now = datetime.now(UTC)
        install_id = str(req.install_id)
        token = generate_token()
        ip_hash = hash_ip(client_ip) if client_ip else None
        existing = await self.devices.get_by_install_id(install_id)
        if existing is not None:
            if result.status != AttestationStatus.VERIFIED or existing.platform != req.platform:
                raise AppError(ErrorCode.DEVICE_EXISTS, "Device already registered", 409)
            await invalidate_auth_cache(self.cache, existing.token_hash)
            existing.token_hash = hash_token(token)
            existing.app_version = req.app_version
            existing.os_version = req.os_version
            existing.attestation_status = result.status
            existing.attested_at = now
            existing.attestation_key_id = result.key_id or existing.attestation_key_id
            existing.last_seen_at = now
            existing.last_ip_hash = ip_hash
            await self.audit.add("device.reregister", target_type="device", target_id=str(existing.id))
            await self.session.commit()
            log.info("device_reregistered", device_id=str(existing.id))
            return RegisterResult(existing, token)

        device = Device(
            install_id=install_id,
            token_hash=hash_token(token),
            platform=req.platform,
            app_version=req.app_version,
            os_version=req.os_version,
            attestation_status=result.status,
            attested_at=now if result.status == AttestationStatus.VERIFIED else None,
            attestation_key_id=result.key_id,
            tier=Tier.FREE,
            last_seen_at=now,
            last_ip_hash=ip_hash,
        )
        try:
            await self.devices.add(device)
            await self.session.commit()
        except IntegrityError as exc:
            await self.session.rollback()
            raise AppError(ErrorCode.DEVICE_EXISTS, "Device already registered", 409) from exc
        log.info("device_registered", device_id=str(device.id), platform=device.platform.value)
        return RegisterResult(device, token)

    async def rotate_token(self, device_id: uuid.UUID) -> str:
        """Issue a new token and invalidate the old one."""
        device = await self._get(device_id)
        await invalidate_auth_cache(self.cache, device.token_hash)
        token = generate_token()
        device.token_hash = hash_token(token)
        await self.session.commit()
        return token

    async def me(self, device_id: uuid.UUID) -> DeviceMeResponse:
        """Tier, entitlement expiry, limits and linked-device count."""
        device = await self._get(device_id)
        ents = EntitlementService(self.session, self.settings)
        info = await ents.refresh_tier(device)
        await self.session.commit()
        linked = 1
        if info.entitlement is not None:
            linked = await EntitlementRepository(self.session).link_count(info.entitlement.id)
        return DeviceMeResponse(
            device_id=device.id,
            platform=device.platform,
            tier=info.tier,
            entitlement_expires_at=info.entitlement.expires_at if info.entitlement else None,
            entitlement_auto_renew=info.entitlement.auto_renew if info.entitlement else None,
            linked_device_count=linked,
            attestation_status=device.attestation_status.value,
            limits=DeviceLimits(
                allows_premium_servers=info.allows_premium_servers,
                session_minutes=info.session_minutes,
                daily_data_mb=info.daily_data_mb,
                speed_limit_mbps=info.speed_limit_mbps,
                max_active_peers=self.settings.max_active_peers_per_device,
                max_devices=info.max_devices,
            ),
            data_used_today_mb=await ents.data_used_today_mb(device.id),
        )

    async def delete(self, device_id: uuid.UUID) -> None:
        """Revoke all peers on nodes and delete every row belonging to the device."""
        device = await self._get(device_id)
        await PeerService(self.session, self.cache, self.settings, self.node_factory).revoke_all_for_device(device.id)
        await invalidate_auth_cache(self.cache, device.token_hash)
        await self.devices.delete(device)
        await self.session.commit()
        log.info("device_deleted", device_id=str(device_id))

    async def set_ban(self, device_id: uuid.UUID, banned: bool, reason: str | None, actor_id: uuid.UUID) -> Device:
        """Admin: ban (revokes peers) or unban a device."""
        device = await self._get(device_id)
        device.is_banned = banned
        device.ban_reason = reason if banned else None
        await self.audit.add(
            "device.ban" if banned else "device.unban",
            actor_admin_id=actor_id,
            target_type="device",
            target_id=str(device.id),
            meta={"reason": reason} if reason else {},
        )
        await self.session.commit()
        await invalidate_auth_cache(self.cache, device.token_hash)
        if banned:
            await PeerService(self.session, self.cache, self.settings, self.node_factory).revoke_all_for_device(
                device.id
            )
        return device

    async def admin_patch(self, device_id: uuid.UUID, patch: DevicePatch, actor_id: uuid.UUID) -> Device:
        """Admin: ban/unban, grant premium for N days, or revoke manual premium."""
        if patch.is_banned is not None:
            await self.set_ban(device_id, patch.is_banned, patch.ban_reason, actor_id)
        device = await self._get(device_id)
        ents = EntitlementService(self.session, self.settings)
        if patch.grant_premium_days:
            await ents.grant_manual(device, patch.grant_premium_days)
            await self.audit.add(
                "device.grant_premium",
                actor_admin_id=actor_id,
                target_type="device",
                target_id=str(device.id),
                meta={"days": patch.grant_premium_days},
            )
            await self.session.commit()
        if patch.revoke_manual_premium:
            await ents.revoke_manual(device)
            await self.audit.add(
                "device.revoke_premium", actor_admin_id=actor_id, target_type="device", target_id=str(device.id)
            )
            await self.session.commit()
            await PeerService(self.session, self.cache, self.settings, self.node_factory).revoke_premium_for_devices(
                [device.id]
            )
        await self.session.refresh(device)
        return device

    async def _get(self, device_id: uuid.UUID) -> Device:
        device = await self.devices.get(device_id)
        if device is None:
            raise not_found("Device")
        return device
