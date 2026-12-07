"""Admin stats, app-config editing and audit log."""

from typing import Annotated, Any

from fastapi import APIRouter, Query

from app.api.deps import AdminDep, CacheDep, DbSession
from app.repositories import AuditRepository
from app.schemas.admin import AppConfigPatch, StatsOut
from app.schemas.app_config import AppConfigOut
from app.services.app_config_service import AppConfigService, StatsService

router = APIRouter(tags=["admin-stats"])


@router.get("/stats", response_model=StatsOut)
async def stats(admin: AdminDep, db: DbSession) -> StatsOut:
    """Active devices, premium count, peers per server, connections today."""
    return await StatsService(db).stats()


@router.patch("/app-config", response_model=AppConfigOut)
async def patch_app_config(body: AppConfigPatch, admin: AdminDep, db: DbSession, cache: CacheDep) -> AppConfigOut:
    """Edit min version / force update / maintenance message / privacy URL."""
    return await AppConfigService(db, cache).patch(body, admin.id)


@router.get("/audit-logs")
async def audit_logs(
    admin: AdminDep, db: DbSession, limit: Annotated[int, Query(ge=1, le=500)] = 100
) -> list[dict[str, Any]]:
    """Most recent audit entries."""
    return [
        {
            "id": str(a.id),
            "created_at": a.created_at.isoformat(),
            "actor_admin_id": str(a.actor_admin_id) if a.actor_admin_id else None,
            "action": a.action,
            "target_type": a.target_type,
            "target_id": a.target_id,
            "metadata": a.meta,
        }
        for a in await AuditRepository(db).recent(limit)
    ]
