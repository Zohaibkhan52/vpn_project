"""HTTP middleware: request id + access log, secure headers, admin IP allow-list."""

from __future__ import annotations

import ipaddress
import re
import time
import uuid

import structlog
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import JSONResponse, Response

from app.core.config import get_settings

log = structlog.get_logger("http")
_REQUEST_ID_RE = re.compile(r"^[A-Za-z0-9\-]{8,64}$")


class RequestContextMiddleware(BaseHTTPMiddleware):
    """Assign a request id, bind it to the log context, and log one line per request (no query/body)."""

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        incoming = request.headers.get("x-request-id", "")
        request_id = incoming if _REQUEST_ID_RE.match(incoming) else uuid.uuid4().hex
        request.state.request_id = request_id
        structlog.contextvars.clear_contextvars()
        structlog.contextvars.bind_contextvars(request_id=request_id)
        start = time.perf_counter()
        response = await call_next(request)
        response.headers["X-Request-ID"] = request_id
        if request.url.path not in ("/health", "/metrics"):
            log.info(
                "request",
                method=request.method,
                path=request.url.path,
                status=response.status_code,
                duration_ms=round((time.perf_counter() - start) * 1000, 1),
            )
        return response


class SecureHeadersMiddleware(BaseHTTPMiddleware):
    """Add security headers to every response (HSTS is also set by Nginx)."""

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        response = await call_next(request)
        h = response.headers
        h.setdefault("Strict-Transport-Security", "max-age=63072000; includeSubDomains; preload")
        h.setdefault("X-Content-Type-Options", "nosniff")
        h.setdefault("X-Frame-Options", "DENY")
        h.setdefault("Referrer-Policy", "no-referrer")
        h.setdefault("Permissions-Policy", "geolocation=(), camera=(), microphone=()")
        h.setdefault("Cross-Origin-Opener-Policy", "same-origin")
        if not request.url.path.startswith(("/docs", "/redoc")):
            h.setdefault("Content-Security-Policy", "default-src 'none'; frame-ancestors 'none'")
        if request.url.path.startswith(get_settings().api_v1_prefix):
            h.setdefault("Cache-Control", "no-store")
        return response


def ip_allowed(ip: str | None, allowlist: list[str]) -> bool:
    """Return True if `ip` is inside any entry of `allowlist` (empty list allows all)."""
    if not allowlist:
        return True
    if not ip:
        return False
    try:
        addr = ipaddress.ip_address(ip)
    except ValueError:
        return False
    for entry in allowlist:
        try:
            if addr in ipaddress.ip_network(entry, strict=False):
                return True
        except ValueError:
            continue
    return False


class AdminIPAllowlistMiddleware(BaseHTTPMiddleware):
    """Reject admin routes from IPs outside ADMIN_IP_ALLOWLIST (when set)."""

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        settings = get_settings()
        admin_prefix = f"{settings.api_v1_prefix}/admin"
        if request.url.path.startswith(admin_prefix):
            client = request.client.host if request.client else None
            if not ip_allowed(client, settings.admin_ip_allowlist_list):
                return JSONResponse(
                    {
                        "error": {
                            "code": "FORBIDDEN",
                            "message": "Forbidden",
                            "request_id": getattr(request.state, "request_id", None),
                        }
                    },
                    status_code=403,
                )
        return await call_next(request)
