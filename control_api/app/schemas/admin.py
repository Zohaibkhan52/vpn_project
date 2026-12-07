"""Admin API schemas."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, EmailStr, Field

from app.models.enums import AttestationStatus, Platform, Tier


class LoginRequest(BaseModel):
    """Step 1: email + password."""

    email: EmailStr
    password: str = Field(min_length=1, max_length=256)


class LoginStep1Response(BaseModel):
    """Short-lived token to present with the TOTP code."""

    mfa_token: str
    expires_in: int


class TotpRequest(BaseModel):
    """Step 2: TOTP code."""

    mfa_token: str
    totp_code: str = Field(pattern=r"^\d{6}$")


class TokenPair(BaseModel):
    """Access (JWT) + rotating refresh token."""

    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in: int


class RefreshRequest(BaseModel):
    """Refresh / logout payload."""

    refresh_token: str = Field(min_length=10, max_length=256)


class DeviceAdminOut(BaseModel):
    """Admin view of a device."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    install_id: str
    platform: Platform
    app_version: str
    os_version: str
    attestation_status: AttestationStatus
    tier: Tier
    is_banned: bool
    ban_reason: str | None
    last_seen_at: datetime | None
    created_at: datetime


class DeviceListOut(BaseModel):
    """Paginated device list."""

    items: list[DeviceAdminOut]
    total: int


class DevicePatch(BaseModel):
    """Ban/unban or grant premium manually."""

    is_banned: bool | None = None
    ban_reason: str | None = Field(default=None, max_length=255)
    grant_premium_days: int | None = Field(default=None, ge=1, le=3650)
    revoke_manual_premium: bool | None = None


class StatsOut(BaseModel):
    """Dashboard numbers."""

    total_devices: int
    active_devices_24h: int
    premium_devices: int
    live_entitlements: int
    connections_today: int
    peers_per_server: list[dict[str, Any]]


class AppConfigPatch(BaseModel):
    """Editable app-config fields."""

    min_supported_version: str | None = Field(default=None, max_length=32)
    latest_version: str | None = Field(default=None, max_length=32)
    force_update: bool | None = None
    maintenance: bool | None = None
    maintenance_message: str | None = Field(default=None, max_length=500)
    privacy_policy_url: str | None = Field(default=None, max_length=500)
