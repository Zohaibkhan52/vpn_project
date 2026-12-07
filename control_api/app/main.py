"""FastAPI application factory."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import sentry_sdk
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from prometheus_fastapi_instrumentator import Instrumentator
from slowapi.middleware import SlowAPIMiddleware

from app.api.system import cron_router
from app.api.system import router as system_router
from app.api.v1 import api_router
from app.core.cache import get_cache
from app.core.config import get_settings
from app.core.exceptions import register_exception_handlers
from app.core.logging import configure_logging, scrub_sentry_event
from app.core.middleware import AdminIPAllowlistMiddleware, RequestContextMiddleware, SecureHeadersMiddleware
from app.core.rate_limit import limiter
from app.db.session import dispose_engine


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    """Startup/shutdown hooks. Tables are never auto-created: run Alembic migrations."""
    yield
    await get_cache().close()
    await dispose_engine()


def create_app() -> FastAPI:
    """Build the control API application."""
    settings = get_settings()
    configure_logging(settings.log_level, json_logs=settings.env != "development")
    if settings.sentry_dsn:
        sentry_sdk.init(
            dsn=settings.sentry_dsn,
            environment=settings.env,
            traces_sample_rate=0.05,
            before_send=scrub_sentry_event,  # type: ignore[arg-type]
        )

    app = FastAPI(
        title=settings.app_name,
        version="1.0.0",
        lifespan=lifespan,
        docs_url="/docs" if settings.show_docs else None,
        redoc_url="/redoc" if settings.show_docs else None,
        openapi_url="/openapi.json" if settings.show_docs else None,
    )
    app.state.limiter = limiter
    register_exception_handlers(app)

    # Starlette runs the last-added middleware first.
    app.add_middleware(SlowAPIMiddleware)
    app.add_middleware(AdminIPAllowlistMiddleware)
    app.add_middleware(SecureHeadersMiddleware)
    if settings.cors_origin_list:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=settings.cors_origin_list,
            allow_credentials=False,
            allow_methods=["GET", "POST", "PATCH", "DELETE"],
            allow_headers=["Authorization", "Content-Type", "X-Request-ID", "X-App-Version"],
        )
    app.add_middleware(RequestContextMiddleware)

    app.include_router(system_router)
    app.include_router(cron_router)
    app.include_router(api_router, prefix=settings.api_v1_prefix)

    Instrumentator(excluded_handlers=["/health", "/metrics"]).instrument(app).expose(
        app, endpoint="/metrics", include_in_schema=False
    )
    return app


app = create_app()
