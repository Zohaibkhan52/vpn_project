"""Public app configuration (admin-editable, cached 5 minutes) and admin dashboard stats."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.cache import Cache
from app.core.config import Settings, get_settings
from app.models.enums import Tier
from app.repositories import (
    AppSettingRepository,
    AuditRepository,
    DeviceRepository,
    EntitlementRepository,
    PeerRepository,
    ServerRepository,
)
from app.schemas.admin import AppConfigPatch, StatsOut
from app.schemas.app_config import AppConfigOut, FreeTierLimits

APP_CONFIG_KEY = "app_config"
APP_CONFIG_CACHE = "app_config:v1"
APP_CONFIG_TTL = 300


class AppConfigService:
    """Reads/writes the runtime app configuration."""

    def __init__(self, session: AsyncSession, cache: Cache, settings: Settings | None = None) -> None:
        self.session = session
        self.cache = cache
        self.settings = settings or get_settings()
        self.repo = AppSettingRepository(session)

    def _defaults(self) -> dict[str, Any]:
        s = self.settings
        return {
            "min_supported_version": s.min_supported_app_version,
            "latest_version": s.latest_app_version,
            "force_update": False,
            "maintenance": False,
            "maintenance_message": None,
            "privacy_policy_url": s.privacy_policy_url,
        }

    async def get(self) -> AppConfigOut:
        """Current config (cached)."""
        cached = await self.cache.get_json(APP_CONFIG_CACHE)
        if cached is not None:
            return AppConfigOut.model_validate(cached)
        values = {**self._defaults(), **(await self.repo.get(APP_CONFIG_KEY) or {})}
        s = self.settings
        out = AppConfigOut(
            **values,
            free_tier=FreeTierLimits(
                enabled=s.free_tier_enabled,
                session_minutes=s.free_session_minutes or None,
                daily_data_mb=s.free_daily_data_mb or None,
                speed_limit_mbps=s.free_speed_limit_mbps or None,
            ),
            client_generated_keys=s.client_generated_keys,
        )
        await self.cache.set_json(APP_CONFIG_CACHE, out.model_dump(mode="json"), APP_CONFIG_TTL)
        return out

    async def min_supported_version(self) -> str:
        """Minimum app version allowed to register/connect."""
        return (await self.get()).min_supported_version

    async def patch(self, data: AppConfigPatch, actor_id: uuid.UUID) -> AppConfigOut:
        """Admin: update fields."""
        current = {**self._defaults(), **(await self.repo.get(APP_CONFIG_KEY) or {})}
        changes = data.model_dump(exclude_unset=True)
        current.update(changes)
        await self.repo.put(APP_CONFIG_KEY, current)
        await AuditRepository(self.session).add(
            "app_config.update", actor_admin_id=actor_id, target_type="app_config", meta=changes
        )
        await self.session.commit()
        await self.cache.delete(APP_CONFIG_CACHE)
        return await self.get()


class StatsService:
    """Admin dashboard figures."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def stats(self) -> StatsOut:
        """Collect stats."""
        now = datetime.now(UTC)
        devices = DeviceRepository(self.session)
        counts = await PeerRepository(self.session).active_counts_by_server()
        servers = await ServerRepository(self.session).list_all()
        return StatsOut(
            total_devices=await devices.count(),
            active_devices_24h=await devices.count(seen_since=now - timedelta(hours=24)),
            premium_devices=await devices.count(tier=Tier.PREMIUM),
            live_entitlements=await EntitlementRepository(self.session).count_live(now),
            connections_today=await devices.connections_on(now.date()),
            peers_per_server=[
                {
                    "server_id": str(s.id),
                    "name": s.name,
                    "status": s.status.value,
                    "active_peers": counts.get(s.id, 0),
                    "capacity": s.capacity,
                }
                for s in servers
            ],
        )
