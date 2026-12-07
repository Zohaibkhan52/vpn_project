"""Version 1 API router."""

from fastapi import APIRouter

from app.api.v1 import admin, app_config, devices, purchases, servers, vpn, webhooks

api_router = APIRouter()
api_router.include_router(devices.router)
api_router.include_router(app_config.router)
api_router.include_router(servers.router)
api_router.include_router(vpn.router)
api_router.include_router(purchases.router)
api_router.include_router(webhooks.router)
api_router.include_router(admin.router)
