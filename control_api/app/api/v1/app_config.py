"""Public app configuration."""

from fastapi import APIRouter, Response

from app.api.deps import CacheDep, DbSession
from app.schemas.app_config import AppConfigOut
from app.services.app_config_service import APP_CONFIG_TTL, AppConfigService

router = APIRouter(tags=["app-config"])


@router.get("/app-config", response_model=AppConfigOut)
async def get_app_config(response: Response, db: DbSession, cache: CacheDep) -> AppConfigOut:
    """Min supported version, force-update, maintenance, free-tier limits, privacy URL (cached 5 min)."""
    response.headers["Cache-Control"] = f"public, max-age={APP_CONFIG_TTL}"
    return await AppConfigService(db, cache).get()
