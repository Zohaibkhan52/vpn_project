"""Server list for the app."""

from fastapi import APIRouter

from app.api.deps import CacheDep, DbSession, DeviceDep
from app.schemas.server import ServerListResponse, ServerPublic
from app.services.entitlement_service import EntitlementService
from app.services.server_service import ServerService

router = APIRouter(prefix="/servers", tags=["servers"])


@router.get("", response_model=ServerListResponse)
async def list_servers(device: DeviceDep, db: DbSession, cache: CacheDep) -> ServerListResponse:
    """Online servers with load and whether they are locked for this device's tier."""
    info = await EntitlementService(db).resolve(device.id)
    rows = await ServerService(db, cache).list_for_device(info, device.attestation_status)
    return ServerListResponse(servers=[ServerPublic.model_validate(r) for r in rows])


@router.get("/recommended", response_model=ServerPublic)
async def recommended_server(device: DeviceDep, db: DbSession, cache: CacheDep) -> ServerPublic:
    """Lowest-load server this device can use."""
    info = await EntitlementService(db).resolve(device.id)
    server = await ServerService(db, cache).recommended(info, device.attestation_status)
    return ServerPublic(
        id=server.id,
        name=server.name,
        country_code=server.country_code,
        city=server.city,
        load=server.load_percent,
        is_premium=server.is_premium,
        locked=False,
    )
