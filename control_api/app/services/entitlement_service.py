"""Tier resolution, free-tier limits and entitlement ↔ device linking."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.exceptions import AppError, ErrorCode
from app.models import Device, Entitlement
from app.models.enums import EntitlementStatus, Store, Tier
from app.repositories import DeviceRepository, EntitlementRepository, PlanRepository

MB = 1024 * 1024


@dataclass(slots=True)
class TierInfo:
    """Resolved access level of a device."""

    tier: Tier
    entitlement: Entitlement | None
    max_devices: int | None
    allows_premium_servers: bool
    session_minutes: int | None
    daily_data_mb: int | None
    speed_limit_mbps: int | None

    @property
    def is_premium(self) -> bool:
        """True for premium devices."""
        return self.tier == Tier.PREMIUM


def is_live(entitlement: Entitlement, now: datetime | None = None) -> bool:
    """Premium if status active/grace and not expired."""
    now = now or datetime.now(UTC)
    return (
        entitlement.status in (EntitlementStatus.ACTIVE, EntitlementStatus.GRACE)
        and entitlement.expires_at is not None
        and entitlement.expires_at > now
    )


def _positive(value: int | None) -> int | None:
    return value if value else None


class EntitlementService:
    """Business rules around premium access."""

    def __init__(self, session: AsyncSession, settings: Settings | None = None) -> None:
        self.session = session
        self.settings = settings or get_settings()
        self.entitlements = EntitlementRepository(session)
        self.devices = DeviceRepository(session)
        self.plans = PlanRepository(session)

    async def resolve(self, device_id: uuid.UUID, now: datetime | None = None) -> TierInfo:
        """Resolve the tier and effective limits for a device."""
        now = now or datetime.now(UTC)
        live = await self.entitlements.live_for_device(device_id, now)
        if live:
            ent = live[0]
            plan = ent.plan
            return TierInfo(
                tier=Tier.PREMIUM,
                entitlement=ent,
                max_devices=plan.max_devices if plan else 1,
                allows_premium_servers=plan.allows_premium_servers if plan else True,
                session_minutes=None,
                daily_data_mb=None,
                speed_limit_mbps=None,
            )
        free_plan = await self.plans.get_by_code("free")
        s = self.settings
        return TierInfo(
            tier=Tier.FREE,
            entitlement=None,
            max_devices=None,
            allows_premium_servers=False,
            session_minutes=_positive(
                free_plan.free_session_minutes
                if free_plan and free_plan.free_session_minutes is not None
                else s.free_session_minutes
            ),
            daily_data_mb=_positive(
                free_plan.free_daily_data_mb
                if free_plan and free_plan.free_daily_data_mb is not None
                else s.free_daily_data_mb
            ),
            speed_limit_mbps=_positive(s.free_speed_limit_mbps),
        )

    async def refresh_tier(self, device: Device) -> TierInfo:
        """Resolve and persist the cached `devices.tier`."""
        info = await self.resolve(device.id)
        if device.tier != info.tier:
            device.tier = info.tier
            await self.session.flush()
        return info

    async def refresh_tiers(self, device_ids: list[uuid.UUID]) -> dict[uuid.UUID, Tier]:
        """Refresh cached tiers for several devices; returns the new tiers."""
        result: dict[uuid.UUID, Tier] = {}
        for device_id in device_ids:
            device = await self.devices.get(device_id)
            if device is not None:
                result[device_id] = (await self.refresh_tier(device)).tier
        return result

    async def data_used_today_mb(self, device_id: uuid.UUID) -> float:
        """Traffic used today (UTC) in MB."""
        usage = await self.devices.get_usage(device_id, datetime.now(UTC).date())
        return round((usage.bytes_used if usage else 0) / MB, 2)

    async def check_free_limits(self, device_id: uuid.UUID, info: TierInfo) -> None:
        """Raise FREE_LIMIT_REACHED if a free device exhausted its daily data cap."""
        if info.is_premium:
            return
        if not self.settings.free_tier_enabled:
            raise AppError(ErrorCode.PREMIUM_REQUIRED, "A subscription is required to connect", 402)
        if info.daily_data_mb is not None:
            used = await self.data_used_today_mb(device_id)
            if used >= info.daily_data_mb:
                raise AppError(
                    ErrorCode.FREE_LIMIT_REACHED,
                    "Daily free data limit reached",
                    403,
                    details={"limit_mb": info.daily_data_mb, "used_mb": used},
                )

    async def link_device(self, entitlement: Entitlement, device: Device) -> None:
        """Link a device, enforcing plan.max_devices (409 DEVICE_LIMIT_REACHED lists linked devices)."""
        if await self.entitlements.is_linked(entitlement.id, device.id):
            return
        max_devices = entitlement.plan.max_devices if entitlement.plan else 1
        linked = await self.entitlements.linked_devices(entitlement.id)
        if len(linked) >= max_devices:
            raise AppError(
                ErrorCode.DEVICE_LIMIT_REACHED,
                f"This subscription is already used on {len(linked)} of {max_devices} devices",
                409,
                details={
                    "max_devices": max_devices,
                    "linked_devices": [
                        {
                            "device_id": str(d.id),
                            "platform": d.platform.value,
                            "last_seen_at": d.last_seen_at.isoformat() if d.last_seen_at else None,
                        }
                        for d in linked
                    ],
                },
            )
        await self.entitlements.link(entitlement.id, device.id)

    async def shares_entitlement(self, device_a: uuid.UUID, device_b: uuid.UUID) -> list[Entitlement]:
        """Entitlements linked to both devices."""
        a = {e.id: e for e in await self.entitlements.for_device(device_a)}
        return [e for e in await self.entitlements.for_device(device_b) if e.id in a]

    async def grant_manual(self, device: Device, days: int, now: datetime | None = None) -> Entitlement:
        """Admin: grant premium for `days` via a manual entitlement."""
        now = now or datetime.now(UTC)
        plan = await self.plans.get_by_code("yearly") or await self.plans.get_by_code("monthly")
        ent = Entitlement(
            store=Store.MANUAL,
            product_id="manual",
            plan_id=plan.id if plan else None,
            original_transaction_id=f"manual:{uuid.uuid4()}",
            status=EntitlementStatus.ACTIVE,
            expires_at=now + timedelta(days=days),
            auto_renew=False,
            last_verified_at=now,
        )
        await self.entitlements.add(ent)
        await self.session.refresh(ent, ["plan"])
        await self.entitlements.link(ent.id, device.id)
        await self.refresh_tier(device)
        return ent

    async def revoke_manual(self, device: Device, now: datetime | None = None) -> None:
        """Admin: revoke all manual entitlements of a device."""
        now = now or datetime.now(UTC)
        for ent in await self.entitlements.for_device(device.id):
            if ent.store == Store.MANUAL and is_live(ent, now):
                ent.status = EntitlementStatus.REVOKED
        await self.session.flush()
        await self.refresh_tier(device)

    async def expire_lapsed(self, now: datetime | None = None) -> list[uuid.UUID]:
        """Mark lapsed entitlements expired; returns ids of devices whose tier may have changed."""
        now = now or datetime.now(UTC)
        affected: list[uuid.UUID] = []
        for ent in await self.entitlements.list_lapsed(now):
            ent.status = EntitlementStatus.EXPIRED
            affected.extend(d.id for d in await self.entitlements.linked_devices(ent.id))
        await self.session.flush()
        return affected
