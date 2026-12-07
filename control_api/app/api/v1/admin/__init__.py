"""Admin API (email + password + TOTP)."""

from fastapi import APIRouter

from app.api.v1.admin import auth, devices, servers, stats

router = APIRouter(prefix="/admin")
router.include_router(auth.router)
router.include_router(servers.router)
router.include_router(devices.router)
router.include_router(stats.router)
