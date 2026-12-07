"""Anonymous device (replaces 'users') and per-day usage counters."""

from __future__ import annotations

import uuid
from datetime import date, datetime

from sqlalchemy import BigInteger, Boolean, Date, ForeignKey, Integer, String, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import TimestampedBase, UTCDateTime
from app.models.enums import AttestationStatus, Platform, Tier, enum_column


class Device(TimestampedBase):
    """An app installation. Identified only by a random install id; contains no PII."""

    __tablename__ = "devices"

    install_id: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    platform: Mapped[Platform] = mapped_column(enum_column(Platform, "platform"), nullable=False)
    app_version: Mapped[str] = mapped_column(String(32), nullable=False)
    os_version: Mapped[str] = mapped_column(String(32), nullable=False)
    attestation_status: Mapped[AttestationStatus] = mapped_column(
        enum_column(AttestationStatus, "attestation_status"),
        default=AttestationStatus.UNVERIFIED,
        nullable=False,
    )
    attested_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    attestation_key_id: Mapped[str | None] = mapped_column(String(128))
    tier: Mapped[Tier] = mapped_column(enum_column(Tier, "tier"), default=Tier.FREE, nullable=False)
    is_banned: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    ban_reason: Mapped[str | None] = mapped_column(String(255))
    last_seen_at: Mapped[datetime | None] = mapped_column(UTCDateTime, index=True)
    last_ip_hash: Mapped[str | None] = mapped_column(String(64))


class DeviceDailyUsage(TimestampedBase):
    """Per-device per-UTC-day traffic and connection counters (for free-tier caps and stats)."""

    __tablename__ = "device_daily_usage"
    __table_args__ = (UniqueConstraint("device_id", "day", name="uq_device_daily_usage_device_day"),)

    device_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("devices.id", ondelete="CASCADE"), nullable=False, index=True
    )
    day: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    bytes_used: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)
    connections: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
