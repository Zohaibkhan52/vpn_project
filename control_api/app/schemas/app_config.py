"""Public app configuration."""

from __future__ import annotations

from pydantic import BaseModel


class FreeTierLimits(BaseModel):
    
    """Free-tier limits shown in the app."""

    enabled: bool
    session_minutes: int | None
    daily_data_mb: int | None
    speed_limit_mbps: int | None


class AppConfigOut(BaseModel):

    """Startup configuration for the app."""

    min_supported_version: str
    latest_version: str
    force_update: bool
    maintenance: bool
    maintenance_message: str | None
    privacy_policy_url: str
    free_tier: FreeTierLimits
    client_generated_keys: bool
