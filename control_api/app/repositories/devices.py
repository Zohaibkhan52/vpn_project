"""Device and daily-usage persistence."""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from datetime import date, datetime

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Device, DeviceDailyUsage
from app.models.enums import Platform, Tier


class DeviceRepository:
    """Queries on `devices` and `device_daily_usage`."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get(self, device_id: uuid.UUID) -> Device | None:
        """Fetch a device by id."""
        return await self.session.get(Device, device_id)

    async def get_by_token_hash(self, token_hash: str) -> Device | None:
        """Fetch a device by the SHA-256 of its token."""
        return await self.session.scalar(select(Device).where(Device.token_hash == token_hash))

    async def get_by_install_id(self, install_id: str) -> Device | None:
        """Fetch a device by install id."""
        return await self.session.scalar(select(Device).where(Device.install_id == install_id))

    async def add(self, device: Device) -> Device:
        """Insert a device."""
        self.session.add(device)
        await self.session.flush()
        return device

    async def delete(self, device: Device) -> None:
        """Delete a device (cascades to peers, links and usage)."""
        await self.session.delete(device)
        await self.session.flush()

    async def touch(self, device_id: uuid.UUID, seen_at: datetime, ip_hash: str | None) -> None:
        """Update last_seen_at / last_ip_hash."""
        values: dict[str, object] = {"last_seen_at": seen_at}
        if ip_hash:
            values["last_ip_hash"] = ip_hash
        await self.session.execute(update(Device).where(Device.id == device_id).values(**values))

    async def search(
        self,
        install_id: str | None,
        platform: Platform | None,
        tier: Tier | None,
        is_banned: bool | None,
        limit: int,
        offset: int,
    ) -> tuple[Sequence[Device], int]:
        """Admin search with pagination; returns (items, total)."""
        stmt = select(Device)
        if install_id:
            stmt = stmt.where(Device.install_id == install_id)
        if platform:
            stmt = stmt.where(Device.platform == platform)
        if tier:
            stmt = stmt.where(Device.tier == tier)
        if is_banned is not None:
            stmt = stmt.where(Device.is_banned == is_banned)
        total = await self.session.scalar(select(func.count()).select_from(stmt.subquery()))
        rows = await self.session.scalars(stmt.order_by(Device.created_at.desc()).limit(limit).offset(offset))
        return rows.all(), int(total or 0)

    async def count(self, *, tier: Tier | None = None, seen_since: datetime | None = None) -> int:
        """Count devices, optionally by tier / recent activity."""
        stmt = select(func.count(Device.id))
        if tier:
            stmt = stmt.where(Device.tier == tier)
        if seen_since:
            stmt = stmt.where(Device.last_seen_at >= seen_since)
        return int(await self.session.scalar(stmt) or 0)

    async def list_inactive_ids(self, before: datetime, limit: int = 500) -> list[uuid.UUID]:
        """Ids of devices not seen since `before` (or never seen and created before it)."""
        stmt = select(Device.id).where(func.coalesce(Device.last_seen_at, Device.created_at) < before).limit(limit)
        return list((await self.session.scalars(stmt)).all())

    async def set_tier(self, device_ids: Sequence[uuid.UUID], tier: Tier) -> None:
        """Bulk-update the cached tier."""
        if device_ids:
            await self.session.execute(update(Device).where(Device.id.in_(device_ids)).values(tier=tier))

    # -- usage ------------------------------------------------------------
    async def get_usage(self, device_id: uuid.UUID, day: date) -> DeviceDailyUsage | None:
        """Usage row for a device/day."""
        return await self.session.scalar(
            select(DeviceDailyUsage).where(DeviceDailyUsage.device_id == device_id, DeviceDailyUsage.day == day)
        )

    async def add_usage(
        self, device_id: uuid.UUID, day: date, *, bytes_used: int = 0, connections: int = 0
    ) -> DeviceDailyUsage:
        """Increment usage counters, creating the row when needed."""
        row = await self.get_usage(device_id, day)
        if row is None:
            row = DeviceDailyUsage(device_id=device_id, day=day, bytes_used=0, connections=0)
            self.session.add(row)
        row.bytes_used += bytes_used
        row.connections += connections
        await self.session.flush()
        return row

    async def connections_on(self, day: date) -> int:
        """Total connections recorded on a day."""
        stmt = select(func.coalesce(func.sum(DeviceDailyUsage.connections), 0)).where(DeviceDailyUsage.day == day)
        return int(await self.session.scalar(stmt) or 0)
