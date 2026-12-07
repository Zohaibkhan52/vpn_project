"""Admin device search, ban/unban and manual premium."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Query

from app.api.deps import AdminDep, CacheDep, DbSession, NodeFactoryDep
from app.core.exceptions import not_found
from app.models.enums import Platform, Tier
from app.repositories import DeviceRepository
from app.schemas.admin import DeviceAdminOut, DeviceListOut, DevicePatch
from app.services.device_service import DeviceService

router = APIRouter(prefix="/devices", tags=["admin-devices"])


@router.get("", response_model=DeviceListOut)
async def search_devices(
    admin: AdminDep,
    db: DbSession,
    install_id: str | None = None,
    platform: Platform | None = None,
    tier: Tier | None = None,
    is_banned: bool | None = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> DeviceListOut:
    """Search devices by install_id / platform / tier / ban status."""
    items, total = await DeviceRepository(db).search(install_id, platform, tier, is_banned, limit, offset)
    return DeviceListOut(items=[DeviceAdminOut.model_validate(d) for d in items], total=total)


@router.get("/{device_id}", response_model=DeviceAdminOut)
async def get_device(device_id: uuid.UUID, admin: AdminDep, db: DbSession) -> DeviceAdminOut:
    """One device."""
    device = await DeviceRepository(db).get(device_id)
    if device is None:
        raise not_found("Device")
    return DeviceAdminOut.model_validate(device)


@router.patch("/{device_id}", response_model=DeviceAdminOut)
async def patch_device(
    device_id: uuid.UUID, body: DevicePatch, admin: AdminDep, db: DbSession, cache: CacheDep, nodes: NodeFactoryDep
) -> DeviceAdminOut:
    """Ban/unban, grant premium for N days, or revoke manual premium."""
    device = await DeviceService(db, cache, node_factory=nodes).admin_patch(device_id, body, admin.id)
    return DeviceAdminOut.model_validate(device)
