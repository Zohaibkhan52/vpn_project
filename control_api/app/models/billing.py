"""Plans, store entitlements, device links and processed webhook events."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import Boolean, ForeignKey, Integer, String, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import TimestampedBase, UTCDateTime, utcnow
from app.models.enums import EntitlementStatus, Store, enum_column


class Plan(TimestampedBase):
    """A purchasable (or free) plan."""

    __tablename__ = "plans"

    code: Mapped[str] = mapped_column(String(32), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(64), nullable=False)
    max_devices: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    allows_premium_servers: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    free_session_minutes: Mapped[int | None] = mapped_column(Integer)
    free_daily_data_mb: Mapped[int | None] = mapped_column(Integer)
    store_product_id_android: Mapped[str | None] = mapped_column(String(128), index=True)
    store_product_id_ios: Mapped[str | None] = mapped_column(String(128), index=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class Entitlement(TimestampedBase):
    """Premium access granted by a store purchase (or manually by an admin)."""

    __tablename__ = "entitlements"

    store: Mapped[Store] = mapped_column(enum_column(Store, "store"), nullable=False)
    product_id: Mapped[str] = mapped_column(String(128), nullable=False)
    plan_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("plans.id", ondelete="SET NULL"))
    original_transaction_id: Mapped[str | None] = mapped_column(String(128), unique=True)
    purchase_token_hash: Mapped[str | None] = mapped_column(String(64), unique=True)
    status: Mapped[EntitlementStatus] = mapped_column(
        enum_column(EntitlementStatus, "entitlement_status"), nullable=False, index=True
    )
    expires_at: Mapped[datetime | None] = mapped_column(UTCDateTime, index=True)
    auto_renew: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    last_verified_at: Mapped[datetime | None] = mapped_column(UTCDateTime)

    plan: Mapped[Plan | None] = relationship(lazy="joined")


class EntitlementDevice(TimestampedBase):
    """Link between an entitlement and a device (at most plan.max_devices per entitlement)."""

    __tablename__ = "entitlement_devices"
    __table_args__ = (UniqueConstraint("entitlement_id", "device_id", name="uq_entitlement_devices_pair"),)

    entitlement_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("entitlements.id", ondelete="CASCADE"), nullable=False, index=True
    )
    device_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("devices.id", ondelete="CASCADE"), nullable=False, index=True
    )
    linked_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, nullable=False)


class WebhookEvent(TimestampedBase):
    """Processed store notification ids, for idempotency."""

    __tablename__ = "webhook_events"
    __table_args__ = (UniqueConstraint("provider", "event_id", name="uq_webhook_events_provider_event"),)

    provider: Mapped[str] = mapped_column(String(16), nullable=False)
    event_id: Mapped[str] = mapped_column(String(128), nullable=False)
    event_type: Mapped[str | None] = mapped_column(String(64))
