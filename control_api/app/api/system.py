"""Health/readiness and internal cron endpoints."""

from typing import Any

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from sqlalchemy import text

from app.api.deps import CacheDep, DbSession, NodeFactoryDep, require_cron_secret
from app.core.exceptions import not_found
from app.core.rate_limit import limiter
from app.db.session import get_session_factory
from app.workers.jobs import JOBS

router = APIRouter(tags=["system"])


@router.get("/health")
@limiter.exempt
async def health(request: Request) -> dict[str, str]:
    """Liveness: the process is up."""
    return {"status": "ok"}


@router.get("/ready")
@limiter.exempt
async def ready(request: Request, db: DbSession, cache: CacheDep) -> JSONResponse:
    """Readiness: database and cache reachable."""
    checks: dict[str, str] = {}
    try:
        await db.execute(text("SELECT 1"))
        checks["database"] = "ok"
    except Exception:
        checks["database"] = "error"
    try:
        checks["cache"] = "ok" if await cache.ping() else "error"
    except Exception:
        checks["cache"] = "error"
    ok = all(v == "ok" for v in checks.values())
    return JSONResponse({"status": "ok" if ok else "unavailable", "checks": checks}, status_code=200 if ok else 503)


cron_router = APIRouter(prefix="/internal/cron", tags=["internal"], dependencies=[Depends(require_cron_secret)])


async def _run(job: str, cache: Any, nodes: Any) -> dict[str, Any]:
    fn = JOBS.get(job)
    if fn is None:
        raise not_found("Job")
    return {"job": job, "result": await fn(get_session_factory(), cache, nodes)}


@cron_router.post("/{job}")
@limiter.exempt
async def run_job_post(request: Request, job: str, cache: CacheDep, nodes: NodeFactoryDep) -> dict[str, Any]:
    """Run a scheduled job now (Vercel / external scheduler)."""
    return await _run(job, cache, nodes)


@cron_router.get("/{job}")
@limiter.exempt
async def run_job_get(request: Request, job: str, cache: CacheDep, nodes: NodeFactoryDep) -> dict[str, Any]:
    """Same as POST — Vercel Cron Jobs issue GET requests."""
    return await _run(job, cache, nodes)
