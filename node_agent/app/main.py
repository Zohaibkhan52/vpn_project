"""Node agent application (run: `uvicorn app.main:app --host <private-ip> --port 8443 --ssl-*`)."""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.config import get_settings
from app.routes import router
from app.wireguard import Shaper, WireGuard, WireGuardError

log = logging.getLogger("vpn-agent")


def create_app(wg: WireGuard | None = None) -> FastAPI:
    """Build the agent app. `wg` can be injected for tests."""
    settings = get_settings()
    logging.basicConfig(level=settings.log_level, format="%(asctime)s %(levelname)s %(name)s %(message)s")

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        if settings.shaping_enabled:
            try:
                restored = Shaper(app.state.wg).restore()
                log.info("restored shaping for %d peers", restored)
            except WireGuardError:
                log.exception("failed to restore shaping rules")
        yield

    app = FastAPI(title="VPN node agent", docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)
    app.state.wg = wg or WireGuard(settings)
    app.include_router(router)
    return app


app = create_app()
