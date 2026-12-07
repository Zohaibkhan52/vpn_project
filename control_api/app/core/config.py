"""Application settings loaded from environment variables (pydantic-settings)."""

from __future__ import annotations

import base64
import hashlib
import warnings
from functools import lru_cache
from typing import Literal

from cryptography.fernet import Fernet
from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_INSECURE_DEFAULTS = {
    "",
    "change-me",
    "change-me-64-chars-min",
    "generate-with-Fernet.generate_key()",
}


class Settings(BaseSettings):
    """All runtime configuration. See `.env.example` for documentation of each value."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore", case_sensitive=False)

    env: Literal["production", "staging", "development", "test"] = "development"
    app_name: str = "VPN API"
    api_v1_prefix: str = "/api/v1"
    log_level: str = "INFO"

    database_url: str = "postgresql+asyncpg://vpn:password@localhost:5432/vpn"
    db_pool_size: int = 10
    db_max_overflow: int = 20
    redis_url: str = ""

    fernet_key: str = "generate-with-Fernet.generate_key()"
    ip_hash_secret: str = "change-me"

    admin_jwt_secret: str = "change-me-64-chars-min"
    admin_jwt_access_ttl_min: int = 15
    admin_refresh_ttl_days: int = 7
    admin_ip_allowlist: str = ""
    admin_max_failed_logins: int = 5
    admin_lockout_minutes: int = 15

    client_generated_keys: bool = True
    attestation_mode: Literal["enforce", "log", "off"] = "log"
    attestation_challenge_ttl_sec: int = 300
    apple_app_attest_root_ca_path: str = ""
    apple_app_attest_environment: Literal["production", "development"] = "production"

    google_play_package_name: str = "com.example.vpn"
    google_service_account_json_path: str = ""
    google_pubsub_audience: str = ""
    google_pubsub_service_account_email: str = ""

    apple_bundle_id: str = "com.example.vpn"
    apple_app_apple_id: int | None = None
    apple_team_id: str = ""
    apple_issuer_id: str = ""
    apple_key_id: str = ""
    apple_private_key_path: str = ""
    apple_root_ca_path: str = ""
    apple_environment: Literal["Production", "Sandbox"] = "Production"

    free_tier_enabled: bool = True
    free_session_minutes: int = 60
    free_daily_data_mb: int = 0
    free_speed_limit_mbps: int = 0
    unverified_max_free_servers: int = 0
    max_active_peers_per_device: int = 3
    inactive_device_delete_days: int = 180
    stale_peer_days: int = 7

    min_supported_app_version: str = "1.0.0"
    latest_app_version: str = "1.0.0"
    privacy_policy_url: str = "https://example.com/privacy"

    cors_origins: str = ""
    sentry_dsn: str = ""
    deploy_target: Literal["docker", "vercel"] = "docker"
    cron_secret: str = "change-me"
    wg_default_mtu: int = 1280
    wg_default_dns: str = "1.1.1.1, 2606:4700:4700::1111"
    wg_default_ipv6_subnet: str = "fd42:42:42::/64"

    node_timeout_sec: float = 5.0
    node_ca_bundle: str = ""
    node_retries: int = 2
    node_offline_after_failures: int = 3

    rate_limit_enabled: bool = True
    rate_limit_global: str = "120/minute"
    rate_limit_register: str = "30/hour"
    rate_limit_connect: str = "30/minute"
    rate_limit_purchase: str = "10/minute"
    rate_limit_admin_login: str = "5/minute"

    docs_enabled: bool | None = Field(default=None)

    @property
    def is_production(self) -> bool:
        """True for production deployments."""
        return self.env == "production"

    @property
    def is_serverless(self) -> bool:
        """True when running on Vercel (no worker, NullPool)."""
        return self.deploy_target == "vercel"

    @property
    def cors_origin_list(self) -> list[str]:
        """CORS origins as a list."""
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def admin_ip_allowlist_list(self) -> list[str]:
        """Admin IP allow-list entries (IPs or CIDRs)."""
        return [o.strip() for o in self.admin_ip_allowlist.split(",") if o.strip()]

    @property
    def show_docs(self) -> bool:
        """Whether /docs and /redoc are exposed."""
        if self.docs_enabled is not None:
            return self.docs_enabled
        return not self.is_production

    @property
    def rate_limiting_active(self) -> bool:
        """Rate limiting is off on serverless without Redis (spec 11.1)."""
        if not self.rate_limit_enabled:
            return False
        return not (self.is_serverless and not self.redis_url)

    @model_validator(mode="after")
    def _fail_fast_in_production(self) -> Settings:
        if self.env == "development":
            try:
                Fernet(self.fernet_key.encode())
            except Exception:
                # Local convenience only: a fixed, publicly known key. Never used outside ENV=development.
                warnings.warn("FERNET_KEY not set: using an INSECURE development key", stacklevel=2)
                self.fernet_key = base64.urlsafe_b64encode(hashlib.sha256(b"insecure-dev-fernet-key").digest()).decode()
            return self
        if self.env != "production":
            try:
                Fernet(self.fernet_key.encode())
            except Exception as exc:
                raise ValueError("FERNET_KEY is not a valid Fernet key") from exc
            return self
        problems: list[str] = []
        for name in ("fernet_key", "admin_jwt_secret", "cron_secret", "ip_hash_secret"):
            if getattr(self, name) in _INSECURE_DEFAULTS:
                problems.append(f"{name.upper()} must be set")
        if len(self.admin_jwt_secret) < 64:
            problems.append("ADMIN_JWT_SECRET must be at least 64 characters")
        try:
            Fernet(self.fernet_key.encode())
        except Exception:
            problems.append("FERNET_KEY is not a valid Fernet key")
        if "password@" in self.database_url:
            problems.append("DATABASE_URL uses the default password")
        if self.deploy_target == "docker" and not self.redis_url:
            problems.append("REDIS_URL is required for docker deployments")
        if problems:
            raise ValueError("Invalid production configuration: " + "; ".join(problems))
        return self


@lru_cache
def get_settings() -> Settings:
    """Return the cached settings instance."""
    return Settings()
