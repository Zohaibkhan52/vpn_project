"""FastAPI dependencies: DB session, cache, device auth, admin auth and integration providers."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Annotated

from fastapi import BackgroundTasks, Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.cache import Cache, get_cache
from app.core.config import get_settings
from app.core.exceptions import AppError, ErrorCode
from app.core.security import constant_time_equals, hash_ip, hash_token
from app.db.session import get_db, get_session_factory
from app.models import Admin
from app.models.enums import AttestationStatus, Platform
from app.repositories import DeviceRepository
from app.services.admin_auth_service import AdminAuthService
from app.services.app_config_service import AppConfigService
from app.services.attestation_service import AttestationService
from app.services.device_service import AUTH_CACHE_PREFIX, AUTH_CACHE_TTL, is_version_supported
from app.services.server_service import NodeClientFactory, default_node_client
from app.services.store_billing import AppleBilling, GoogleBilling
from app.services.store_billing.apple import AppStoreClient
from app.services.store_billing.google import GooglePlayClient

SEEN_THROTTLE_PREFIX = "dev:seen:"
SEEN_THROTTLE_SEC = 300

DbSession = Annotated[AsyncSession, Depends(get_db)]


def cache_dep() -> Cache:
    """Process-wide cache."""
    return get_cache()


CacheDep = Annotated[Cache, Depends(cache_dep)]


def node_factory_dep() -> NodeClientFactory:
    """Factory building node-agent clients (overridden in tests)."""
    return default_node_client


NodeFactoryDep = Annotated[NodeClientFactory, Depends(node_factory_dep)]


def google_billing_dep() -> GoogleBilling:
    """Google Play integration."""
    return GooglePlayClient()


def apple_billing_dep() -> AppleBilling:
    """App Store integration."""
    return AppStoreClient()


def attestation_dep(cache: CacheDep) -> AttestationService:
    """Attestation service."""
    return AttestationService(cache)


def client_ip(request: Request) -> str | None:
    """Client IP as seen through the trusted proxy."""
    return request.client.host if request.client else None


@dataclass(slots=True, frozen=True)
class CurrentDevice:
    """Authenticated device (lightweight, cached)."""

    id: uuid.UUID
    platform: Platform
    attestation_status: AttestationStatus


async def _touch_device(device_id: uuid.UUID, ip: str | None) -> None:
    async with get_session_factory()() as session:
        await DeviceRepository(session).touch(device_id, datetime.now(UTC), hash_ip(ip) if ip else None)
        await session.commit()


async def get_current_device(
    request: Request, background: BackgroundTasks, db: DbSession, cache: CacheDep
) -> CurrentDevice:
    """Authenticate `Authorization: Device <token>` (60 s cache), reject banned devices, track last_seen."""
    scheme, _, token = request.headers.get("authorization", "").partition(" ")
    token = token.strip()
    if scheme.lower() != "device" or not token or len(token) > 128:
        raise AppError(ErrorCode.DEVICE_NOT_REGISTERED, "Device token missing or invalid", 401)
    token_hash = hash_token(token)
    key = AUTH_CACHE_PREFIX + token_hash
    data = await cache.get_json(key)
    if data is None:
        device = await DeviceRepository(db).get_by_token_hash(token_hash)
        if device is None:
            raise AppError(ErrorCode.DEVICE_NOT_REGISTERED, "Device token missing or invalid", 401)
        data = {
            "id": str(device.id),
            "platform": device.platform.value,
            "attestation_status": device.attestation_status.value,
            "banned": device.is_banned,
        }
        await cache.set_json(key, data, AUTH_CACHE_TTL)
    if data["banned"]:
        raise AppError(ErrorCode.DEVICE_BANNED, "This device has been blocked", 403)

    app_version = request.headers.get("x-app-version")
    if app_version:
        minimum = await AppConfigService(db, cache).min_supported_version()
        if not is_version_supported(app_version, minimum):
            raise AppError(ErrorCode.APP_UPDATE_REQUIRED, "Please update the app", 426)

    device_id = uuid.UUID(data["id"])
    if await cache.set_if_absent(SEEN_THROTTLE_PREFIX + data["id"], "1", SEEN_THROTTLE_SEC):
        background.add_task(_touch_device, device_id, client_ip(request))
    return CurrentDevice(
        id=device_id,
        platform=Platform(data["platform"]),
        attestation_status=AttestationStatus(data["attestation_status"]),
    )


DeviceDep = Annotated[CurrentDevice, Depends(get_current_device)]


async def require_admin(request: Request, db: DbSession, cache: CacheDep) -> Admin:
    """Authenticate an admin via `Authorization: Bearer <access JWT>`."""
    scheme, _, token = request.headers.get("authorization", "").partition(" ")
    if scheme.lower() != "bearer" or not token:
        raise AppError(ErrorCode.UNAUTHORIZED, "Authentication required", 401, headers={"WWW-Authenticate": "Bearer"})
    return await AdminAuthService(db, cache).authenticate_access(token.strip())


AdminDep = Annotated[Admin, Depends(require_admin)]


def require_cron_secret(request: Request) -> None:
    """Protect internal cron endpoints (Vercel sends `Authorization: Bearer <CRON_SECRET>`)."""
    secret = get_settings().cron_secret
    header = request.headers.get("x-cron-secret") or ""
    auth = request.headers.get("authorization", "")
    if auth.lower().startswith("bearer "):
        header = header or auth[7:].strip()
    if not header or not constant_time_equals(header, secret):
        raise AppError(ErrorCode.UNAUTHORIZED, "Unauthorized", 401)
