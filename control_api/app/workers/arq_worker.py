"""ARQ worker: `arq app.workers.arq_worker.WorkerSettings`."""

from __future__ import annotations

from typing import Any

import sentry_sdk
import structlog
from arq import cron
from arq.connections import RedisSettings

from app.core.cache import get_cache
from app.core.config import get_settings
from app.core.logging import configure_logging, scrub_sentry_event
from app.db.session import dispose_engine, get_session_factory
from app.workers.jobs import JOBS

log = structlog.get_logger("worker")


async def startup(ctx: dict[str, Any]) -> None:
    """Initialise logging, Sentry and DB."""
    settings = get_settings()
    configure_logging(settings.log_level)
    if settings.sentry_dsn:
        sentry_sdk.init(dsn=settings.sentry_dsn, environment=settings.env, before_send=scrub_sentry_event)  # type: ignore[arg-type]
    ctx["sf"] = get_session_factory()
    ctx["cache"] = get_cache()


async def shutdown(ctx: dict[str, Any]) -> None:
    """Close resources."""
    await ctx["cache"].close()
    await dispose_engine()


def _wrap(name: str) -> Any:
    async def task(ctx: dict[str, Any]) -> dict[str, Any]:
        result = await JOBS[name](ctx["sf"], ctx["cache"])
        log.info("job_done", job=name, result=result)
        return result

    task.__name__ = name
    task.__qualname__ = name
    return task


node_health = _wrap("node_health")
node_stats = _wrap("node_stats")
expire_sessions = _wrap("expire_sessions")
expire_entitlements = _wrap("expire_entitlements")
daily_cleanup = _wrap("daily_cleanup")
reconcile_peers = _wrap("reconcile_peers")


class WorkerSettings:
    """ARQ configuration with the cron schedule from the spec."""

    redis_settings = RedisSettings.from_dsn(get_settings().redis_url or "redis://localhost:6379/0")
    functions = [node_health, node_stats, expire_sessions, expire_entitlements, daily_cleanup, reconcile_peers]
    cron_jobs = [
        cron(node_health, second={0}, unique=True, timeout=55),
        cron(node_stats, minute=set(range(0, 60, 5)), second={10}, unique=True, timeout=240),
        cron(expire_sessions, minute=set(range(1, 60, 5)), second={20}, unique=True, timeout=240),
        cron(expire_entitlements, minute=set(range(2, 60, 10)), second={30}, unique=True, timeout=500),
        cron(daily_cleanup, hour={3}, minute={15}, unique=True, timeout=3000),
        cron(reconcile_peers, minute={45}, unique=True, timeout=1200),
    ]
    on_startup = startup
    on_shutdown = shutdown
    max_jobs = 4
    job_timeout = 3000
