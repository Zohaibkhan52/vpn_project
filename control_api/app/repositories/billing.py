"""Plans, entitlements, device links and webhook idempotency."""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from datetime import datetime

from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Device, Entitlement, EntitlementDevice, Plan, WebhookEvent
from app.models.enums import EntitlementStatus, Platform

LIVE_STATUSES = (EntitlementStatus.ACTIVE, EntitlementStatus.GRACE)


class PlanRepository:
    """Queries on `plans`."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def list_active(self) -> Sequence[Plan]:
        """All active plans."""
        return (await self.session.scalars(select(Plan).where(Plan.is_active).order_by(Plan.code))).all()

    async def get_by_code(self, code: str) -> Plan | None:
        """Plan by code."""
        return await self.session.scalar(select(Plan).where(Plan.code == code))

    async def get_by_product(self, platform: Platform, product_id: str) -> Plan | None:
        """Plan matching a store product id."""
        col = Plan.store_product_id_android if platform == Platform.ANDROID else Plan.store_product_id_ios
        return await self.session.scalar(select(Plan).where(col == product_id))


class EntitlementRepository:
    """Queries on `entitlements` and `entitlement_devices`."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get(self, entitlement_id: uuid.UUID) -> Entitlement | None:
        """Entitlement by id."""
        return await self.session.get(Entitlement, entitlement_id)

    async def get_by_purchase_token_hash(self, token_hash: str) -> Entitlement | None:
        """Google entitlement by purchase-token hash."""
        return await self.session.scalar(select(Entitlement).where(Entitlement.purchase_token_hash == token_hash))

    async def get_by_original_transaction_id(self, original_tx: str) -> Entitlement | None:
        """Apple entitlement by original transaction id."""
        return await self.session.scalar(select(Entitlement).where(Entitlement.original_transaction_id == original_tx))

    async def add(self, entitlement: Entitlement) -> Entitlement:
        """Insert an entitlement."""
        self.session.add(entitlement)
        await self.session.flush()
        return entitlement

    async def live_for_device(self, device_id: uuid.UUID, now: datetime) -> Sequence[Entitlement]:
        """Active/grace, unexpired entitlements linked to a device."""
        stmt = (
            select(Entitlement)
            .join(EntitlementDevice, EntitlementDevice.entitlement_id == Entitlement.id)
            .where(
                EntitlementDevice.device_id == device_id,
                Entitlement.status.in_(LIVE_STATUSES),
                Entitlement.expires_at > now,
            )
            .order_by(Entitlement.expires_at.desc())
        )
        return (await self.session.scalars(stmt)).unique().all()

    async def for_device(self, device_id: uuid.UUID) -> Sequence[Entitlement]:
        """All entitlements linked to a device."""
        stmt = (
            select(Entitlement)
            .join(EntitlementDevice, EntitlementDevice.entitlement_id == Entitlement.id)
            .where(EntitlementDevice.device_id == device_id)
        )
        return (await self.session.scalars(stmt)).unique().all()

    async def linked_devices(self, entitlement_id: uuid.UUID) -> Sequence[Device]:
        """Devices linked to an entitlement."""
        stmt = (
            select(Device)
            .join(EntitlementDevice, EntitlementDevice.device_id == Device.id)
            .where(EntitlementDevice.entitlement_id == entitlement_id)
            .order_by(EntitlementDevice.linked_at)
        )
        return (await self.session.scalars(stmt)).all()

    async def link_count(self, entitlement_id: uuid.UUID) -> int:
        """Number of devices linked to an entitlement."""
        stmt = select(func.count(EntitlementDevice.id)).where(EntitlementDevice.entitlement_id == entitlement_id)
        return int(await self.session.scalar(stmt) or 0)

    async def is_linked(self, entitlement_id: uuid.UUID, device_id: uuid.UUID) -> bool:
        """Whether a device is linked to an entitlement."""
        stmt = select(EntitlementDevice.id).where(
            EntitlementDevice.entitlement_id == entitlement_id, EntitlementDevice.device_id == device_id
        )
        return (await self.session.scalar(stmt)) is not None

    async def link(self, entitlement_id: uuid.UUID, device_id: uuid.UUID) -> None:
        """Link a device (idempotent)."""
        if await self.is_linked(entitlement_id, device_id):
            return
        self.session.add(EntitlementDevice(entitlement_id=entitlement_id, device_id=device_id))
        await self.session.flush()

    async def unlink(self, entitlement_id: uuid.UUID, device_id: uuid.UUID) -> None:
        """Remove a device link."""
        await self.session.execute(
            delete(EntitlementDevice).where(
                EntitlementDevice.entitlement_id == entitlement_id,
                EntitlementDevice.device_id == device_id,
            )
        )

    async def move_links(self, from_id: uuid.UUID, to_id: uuid.UUID) -> None:
        """Move all device links from one entitlement to another (Google upgrades/downgrades)."""
        for device in await self.linked_devices(from_id):
            await self.link(to_id, device.id)
        await self.session.execute(delete(EntitlementDevice).where(EntitlementDevice.entitlement_id == from_id))

    async def list_lapsed(self, now: datetime) -> Sequence[Entitlement]:
        """Live-status entitlements whose expiry has passed."""
        stmt = select(Entitlement).where(Entitlement.status.in_(LIVE_STATUSES), Entitlement.expires_at <= now)
        return (await self.session.scalars(stmt)).all()

    async def count_live(self, now: datetime) -> int:
        """Number of live entitlements."""
        stmt = select(func.count(Entitlement.id)).where(
            Entitlement.status.in_(LIVE_STATUSES), Entitlement.expires_at > now
        )
        return int(await self.session.scalar(stmt) or 0)


class WebhookEventRepository:
    """Idempotency records for store notifications."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def exists(self, provider: str, event_id: str) -> bool:
        """Whether this event was already processed."""
        stmt = select(WebhookEvent.id).where(WebhookEvent.provider == provider, WebhookEvent.event_id == event_id)
        return (await self.session.scalar(stmt)) is not None

    async def record(self, provider: str, event_id: str, event_type: str | None) -> bool:
        """Record an event; returns False if it was already recorded (race-safe)."""
        try:
            async with self.session.begin_nested():
                self.session.add(WebhookEvent(provider=provider, event_id=event_id, event_type=event_type))
        except IntegrityError:
            return False
        return True
