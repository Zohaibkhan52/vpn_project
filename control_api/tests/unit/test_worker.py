"""ARQ worker wiring."""

from typing import Any

from app.workers import arq_worker


async def test_worker_settings_and_task_wrapper(monkeypatch: Any) -> None:
    names = {f.__name__ for f in arq_worker.WorkerSettings.functions}
    assert names == {
        "node_health",
        "node_stats",
        "expire_sessions",
        "expire_entitlements",
        "daily_cleanup",
        "reconcile_peers",
    }
    assert len(arq_worker.WorkerSettings.cron_jobs) == 6

    async def fake_job(sf: Any, cache: Any) -> dict[str, Any]:
        return {"sf": sf, "cache": cache}

    monkeypatch.setitem(arq_worker.JOBS, "node_health", fake_job)
    ctx: dict[str, Any] = {}
    await arq_worker.startup(ctx)
    assert "sf" in ctx and "cache" in ctx
    assert await arq_worker.node_health(ctx) == {"sf": ctx["sf"], "cache": ctx["cache"]}
    await arq_worker.shutdown(ctx)
