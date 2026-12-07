"""slowapi limiter (Redis storage) with per-IP and per-device keys.

Mobile carriers use CGNAT, so per-IP limits are deliberately loose; the tighter limits are
keyed on the (hashed) device token.
"""

from __future__ import annotations

from collections.abc import Callable

from slowapi import Limiter
from slowapi.util import get_remote_address
from starlette.requests import Request

from app.core.config import get_settings
from app.core.security import hash_token


def ip_key(request: Request) -> str:
    """Rate-limit key by client IP (Nginx/uvicorn proxy headers set request.client)."""
    return "ip:" + (get_remote_address(request) or "unknown")


def device_key(request: Request) -> str:
    """Rate-limit key by device token hash; falls back to IP for unauthenticated calls."""
    header = request.headers.get("authorization", "")
    scheme, _, token = header.partition(" ")
    if scheme.lower() == "device" and token:
        return "dev:" + hash_token(token.strip())[:32]
    return ip_key(request)


def _limit(attr: str) -> Callable[[], str]:
    def provider() -> str:
        return str(getattr(get_settings(), attr))

    return provider


register_limit = _limit("rate_limit_register")
connect_limit = _limit("rate_limit_connect")
purchase_limit = _limit("rate_limit_purchase")
admin_login_limit = _limit("rate_limit_admin_login")


def _build_limiter() -> Limiter:
    settings = get_settings()
    return Limiter(
        key_func=ip_key,
        application_limits=[settings.rate_limit_global],
        storage_uri=settings.redis_url or "memory://",
        enabled=settings.rate_limiting_active,
        headers_enabled=False,
        strategy="fixed-window",
        in_memory_fallback_enabled=bool(settings.redis_url),
        in_memory_fallback=[settings.rate_limit_global],
    )


limiter = _build_limiter()
