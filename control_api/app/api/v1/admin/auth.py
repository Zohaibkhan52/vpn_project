"""Admin login (password → TOTP), refresh rotation and logout."""

from fastapi import APIRouter, Request, Response, status

from app.api.deps import CacheDep, DbSession, client_ip
from app.core.rate_limit import admin_login_limit, limiter
from app.schemas.admin import LoginRequest, LoginStep1Response, RefreshRequest, TokenPair, TotpRequest
from app.services.admin_auth_service import AdminAuthService

router = APIRouter(prefix="/auth", tags=["admin-auth"])


@router.post("/login", response_model=LoginStep1Response)
@limiter.limit(admin_login_limit)
async def login(request: Request, body: LoginRequest, db: DbSession, cache: CacheDep) -> LoginStep1Response:
    """Step 1: email + password → short-lived `mfa_token`."""
    return await AdminAuthService(db, cache).login_password(body.email, body.password, client_ip(request))


@router.post("/login/totp", response_model=TokenPair)
@limiter.limit(admin_login_limit)
async def login_totp(request: Request, body: TotpRequest, db: DbSession, cache: CacheDep) -> TokenPair:
    """Step 2: `mfa_token` + 6-digit TOTP → access JWT (15 min) + refresh token."""
    return await AdminAuthService(db, cache).login_totp(body.mfa_token, body.totp_code)


@router.post("/refresh", response_model=TokenPair)
@limiter.limit(admin_login_limit)
async def refresh(request: Request, body: RefreshRequest, db: DbSession, cache: CacheDep) -> TokenPair:
    """Rotate the refresh token (single use; reuse revokes all sessions)."""
    return await AdminAuthService(db, cache).refresh(body.refresh_token)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(body: RefreshRequest, db: DbSession, cache: CacheDep) -> Response:
    """Revoke the refresh token."""
    await AdminAuthService(db, cache).logout(body.refresh_token)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
