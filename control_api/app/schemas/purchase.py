"""Plans and store-purchase schemas."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.models.enums import EntitlementStatus, Platform, Store


class PlanOut(BaseModel):
    """Public plan info."""

    model_config = ConfigDict(from_attributes=True)

    code: str
    name: str
    max_devices: int
    allows_premium_servers: bool
    free_session_minutes: int | None
    free_daily_data_mb: int | None
    store_product_id_android: str | None
    store_product_id_ios: str | None


class GoogleVerifyRequest(BaseModel):
    """Google Play subscription purchase."""

    product_id: str = Field(min_length=1, max_length=128)
    purchase_token: str = Field(min_length=1, max_length=4096)


class AppleVerifyRequest(BaseModel):
    """StoreKit 2 signed transaction (JWS)."""

    signed_transaction: str = Field(min_length=10, max_length=65536)


class RestoreRequest(BaseModel):
    """Restore: either a Google purchase or an Apple signed transaction."""

    store: Literal["google_play", "app_store"]
    google: GoogleVerifyRequest | None = None
    apple: AppleVerifyRequest | None = None

    @model_validator(mode="after")
    def _payload(self) -> RestoreRequest:
        if self.store == "google_play" and self.google is None:
            raise ValueError("google payload required")
        if self.store == "app_store" and self.apple is None:
            raise ValueError("apple payload required")
        return self


class EntitlementOut(BaseModel):
    """Entitlement state returned after verify/restore."""

    id: uuid.UUID
    store: Store
    product_id: str
    status: EntitlementStatus
    expires_at: datetime | None
    auto_renew: bool
    linked_devices: int
    max_devices: int
    tier: str


class LinkedDeviceOut(BaseModel):
    """Linked device summary shown on DEVICE_LIMIT_REACHED (no identifiers beyond the id)."""

    device_id: uuid.UUID
    platform: Platform
    last_seen_at: datetime | None
