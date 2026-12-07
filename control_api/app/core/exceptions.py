"""Application error codes and uniform JSON error handlers."""

from __future__ import annotations

from enum import StrEnum
from typing import Any

import structlog
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from slowapi.errors import RateLimitExceeded
from starlette.exceptions import HTTPException as StarletteHTTPException

log = structlog.get_logger(__name__)


class ErrorCode(StrEnum):
    """Machine-readable error codes. The mobile app must handle the first block."""

    DEVICE_NOT_REGISTERED = "DEVICE_NOT_REGISTERED"
    DEVICE_BANNED = "DEVICE_BANNED"
    PREMIUM_REQUIRED = "PREMIUM_REQUIRED"
    FREE_LIMIT_REACHED = "FREE_LIMIT_REACHED"
    DEVICE_LIMIT_REACHED = "DEVICE_LIMIT_REACHED"
    SERVER_FULL = "SERVER_FULL"
    SERVER_UNAVAILABLE = "SERVER_UNAVAILABLE"
    APP_UPDATE_REQUIRED = "APP_UPDATE_REQUIRED"
    RATE_LIMITED = "RATE_LIMITED"

    DEVICE_EXISTS = "DEVICE_EXISTS"
    ATTESTATION_FAILED = "ATTESTATION_FAILED"
    PEER_LIMIT_REACHED = "PEER_LIMIT_REACHED"
    INVALID_PURCHASE = "INVALID_PURCHASE"
    NOT_FOUND = "NOT_FOUND"
    VALIDATION_ERROR = "VALIDATION_ERROR"
    UNAUTHORIZED = "UNAUTHORIZED"
    FORBIDDEN = "FORBIDDEN"
    ACCOUNT_LOCKED = "ACCOUNT_LOCKED"
    CONFLICT = "CONFLICT"
    SERVICE_UNAVAILABLE = "SERVICE_UNAVAILABLE"
    INTERNAL_ERROR = "INTERNAL_ERROR"


class AppError(Exception):
    """Domain error rendered as `{"error": {...}}` with the given HTTP status."""

    def __init__(
        self,
        code: ErrorCode,
        message: str,
        status_code: int = 400,
        details: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code
        self.details = details
        self.headers = headers


def not_found(what: str = "Resource") -> AppError:
    """Shortcut for a 404 AppError."""
    return AppError(ErrorCode.NOT_FOUND, f"{what} not found", 404)


def _request_id(request: Request) -> str | None:
    return getattr(request.state, "request_id", None)


def error_response(
    request: Request,
    code: str,
    message: str,
    status_code: int,
    details: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
) -> JSONResponse:
    """Build the uniform error JSON response."""
    body: dict[str, Any] = {"code": code, "message": message, "request_id": _request_id(request)}
    if details:
        body["details"] = details
    return JSONResponse({"error": body}, status_code=status_code, headers=headers)


_HTTP_CODE_MAP = {
    401: ErrorCode.UNAUTHORIZED,
    403: ErrorCode.FORBIDDEN,
    404: ErrorCode.NOT_FOUND,
    405: ErrorCode.VALIDATION_ERROR,
    409: ErrorCode.CONFLICT,
    429: ErrorCode.RATE_LIMITED,
}


def register_exception_handlers(app: FastAPI) -> None:
    """Attach handlers so every error uses the uniform format."""

    @app.exception_handler(AppError)
    async def _app_error(request: Request, exc: AppError) -> JSONResponse:
        return error_response(request, exc.code, exc.message, exc.status_code, exc.details, exc.headers)

    @app.exception_handler(StarletteHTTPException)
    async def _http_error(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        code = _HTTP_CODE_MAP.get(exc.status_code, ErrorCode.INTERNAL_ERROR)
        message = exc.detail if isinstance(exc.detail, str) else "Request failed"
        return error_response(request, code, message, exc.status_code, headers=getattr(exc, "headers", None))

    @app.exception_handler(RequestValidationError)
    async def _validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
        errors = [{"loc": [str(p) for p in e.get("loc", ())], "msg": e.get("msg", "")} for e in exc.errors()]
        return error_response(request, ErrorCode.VALIDATION_ERROR, "Invalid request", 422, details={"errors": errors})

    @app.exception_handler(RateLimitExceeded)
    async def _rate_limited(request: Request, exc: RateLimitExceeded) -> JSONResponse:
        return error_response(
            request, ErrorCode.RATE_LIMITED, "Too many requests, slow down", 429, headers={"Retry-After": "60"}
        )

    @app.exception_handler(Exception)
    async def _unhandled(request: Request, exc: Exception) -> JSONResponse:
        log.exception("unhandled_error", path=request.url.path)
        return error_response(request, ErrorCode.INTERNAL_ERROR, "Internal server error", 500)
