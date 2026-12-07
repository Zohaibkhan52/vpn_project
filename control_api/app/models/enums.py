"""Enumerations shared by models and schemas."""

from enum import StrEnum

import sqlalchemy as sa


class Platform(StrEnum):
    ANDROID = "android"
    IOS = "ios"


class AttestationStatus(StrEnum):
    VERIFIED = "verified"
    UNVERIFIED = "unverified"
    FAILED = "failed"


class Tier(StrEnum):
    FREE = "free"
    PREMIUM = "premium"


class Store(StrEnum):
    GOOGLE_PLAY = "google_play"
    APP_STORE = "app_store"
    MANUAL = "manual"  # granted by an admin


class EntitlementStatus(StrEnum):
    ACTIVE = "active"
    GRACE = "grace"
    EXPIRED = "expired"
    REVOKED = "revoked"
    REFUNDED = "refunded"


class ServerStatus(StrEnum):
    ONLINE = "online"
    OFFLINE = "offline"
    MAINTENANCE = "maintenance"


def enum_column(enum_cls: type[StrEnum], name: str) -> sa.Enum:
    """Portable enum column stored as VARCHAR + CHECK constraint, persisting the enum *values*."""
    return sa.Enum(
        enum_cls,
        name=name,
        native_enum=False,
        create_constraint=True,
        length=20,
        values_callable=lambda e: [m.value for m in e],
        validate_strings=True,
    )
