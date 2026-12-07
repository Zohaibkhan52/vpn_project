"""Admin authentication: Argon2id password → TOTP → short JWT + rotating refresh tokens."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import pyotp
import structlog
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.cache import Cache
from app.core.config import Settings, get_settings
from app.core.exceptions import AppError, ErrorCode
from app.core.security import (
    burn_password_check,
    create_admin_jwt,
    decode_admin_jwt,
    decrypt_secret,
    encrypt_secret,
    generate_token,
    hash_password,
    hash_token,
    verify_password,
)
from app.models import Admin, AdminRefreshToken
from app.repositories import AdminRepository, AuditRepository
from app.schemas.admin import LoginStep1Response, TokenPair

log = structlog.get_logger(__name__)
MFA_TTL = timedelta(minutes=5)
TOTP_USED_PREFIX = "admin:totp:used:"


def _invalid_credentials() -> AppError:
    return AppError(ErrorCode.UNAUTHORIZED, "Invalid credentials", 401)


class AdminAuthService:
    """Login, refresh, logout and admin creation."""

    def __init__(self, session: AsyncSession, cache: Cache, settings: Settings | None = None) -> None:
        self.session = session
        self.cache = cache
        self.settings = settings or get_settings()
        self.admins = AdminRepository(session)
        self.audit = AuditRepository(session)

    async def create_admin(self, email: str, password: str) -> tuple[Admin, str]:
        """Create an admin; returns (admin, otpauth provisioning URI)."""
        if len(password) < 12:
            raise AppError(ErrorCode.VALIDATION_ERROR, "Password must be at least 12 characters", 422)
        secret = pyotp.random_base32()
        admin = Admin(
            email=email.strip().lower(),
            password_hash=hash_password(password),
            totp_secret_encrypted=encrypt_secret(secret),
            is_active=True,
        )
        await self.admins.add(admin)
        await self.audit.add("admin.create", target_type="admin", target_id=str(admin.id))
        await self.session.commit()
        uri = pyotp.TOTP(secret).provisioning_uri(name=admin.email, issuer_name=self.settings.app_name)
        return admin, uri

    async def login_password(self, email: str, password: str, ip: str | None) -> LoginStep1Response:
        """Step 1: verify password; returns a short-lived MFA token."""
        now = datetime.now(UTC)
        admin = await self.admins.get_by_email(email)
        if admin is None or not admin.is_active:
            burn_password_check(password)
            raise _invalid_credentials()
        if admin.locked_until and admin.locked_until > now:
            raise AppError(ErrorCode.ACCOUNT_LOCKED, "Account temporarily locked", 423)
        if not verify_password(admin.password_hash, password):
            await self._register_failure(admin, now, "password")
            raise _invalid_credentials()
        token = create_admin_jwt(admin.id, "mfa", MFA_TTL)
        return LoginStep1Response(mfa_token=token, expires_in=int(MFA_TTL.total_seconds()))

    async def login_totp(self, mfa_token: str, code: str) -> TokenPair:
        """Step 2: verify TOTP (no replay) and issue tokens."""
        now = datetime.now(UTC)
        try:
            admin_id = decode_admin_jwt(mfa_token, "mfa")
        except ValueError as exc:
            raise _invalid_credentials() from exc
        admin = await self.admins.get(admin_id)
        if admin is None or not admin.is_active:
            raise _invalid_credentials()
        if admin.locked_until and admin.locked_until > now:
            raise AppError(ErrorCode.ACCOUNT_LOCKED, "Account temporarily locked", 423)
        totp = pyotp.TOTP(decrypt_secret(admin.totp_secret_encrypted))
        if not totp.verify(code, valid_window=1):
            await self._register_failure(admin, now, "totp")
            raise _invalid_credentials()
        if not await self.cache.set_if_absent(f"{TOTP_USED_PREFIX}{admin.id}:{code}", "1", 120):
            raise _invalid_credentials()
        admin.failed_login_count = 0
        admin.locked_until = None
        admin.last_login_at = now
        pair = await self._issue(admin.id, now)
        await self.audit.add("admin.login", actor_admin_id=admin.id, target_type="admin", target_id=str(admin.id))
        await self.session.commit()
        return pair

    async def refresh(self, refresh_token: str) -> TokenPair:
        """Rotate a refresh token. Reuse of a revoked token revokes the whole family."""
        now = datetime.now(UTC)
        row = await self.admins.get_refresh_token(hash_token(refresh_token))
        if row is None:
            raise _invalid_credentials()
        if row.revoked_at is not None:
            await self.admins.revoke_all_refresh_tokens(row.admin_id, now)
            await self.audit.add(
                "admin.refresh_reuse", actor_admin_id=row.admin_id, target_type="admin", target_id=str(row.admin_id)
            )
            await self.session.commit()
            log.warning("admin_refresh_token_reuse", admin_id=str(row.admin_id))
            raise _invalid_credentials()
        if row.expires_at <= now:
            raise _invalid_credentials()
        admin = await self.admins.get(row.admin_id)
        if admin is None or not admin.is_active:
            raise _invalid_credentials()
        row.revoked_at = now
        pair = await self._issue(admin.id, now)
        await self.session.commit()
        return pair

    async def logout(self, refresh_token: str) -> None:
        """Revoke a refresh token (idempotent)."""
        row = await self.admins.get_refresh_token(hash_token(refresh_token))
        if row is not None and row.revoked_at is None:
            row.revoked_at = datetime.now(UTC)
            await self.audit.add("admin.logout", actor_admin_id=row.admin_id)
            await self.session.commit()

    async def authenticate_access(self, token: str) -> Admin:
        """Validate an access JWT and return the active admin."""
        try:
            admin_id = decode_admin_jwt(token, "access")
        except ValueError as exc:
            raise AppError(ErrorCode.UNAUTHORIZED, "Invalid or expired token", 401) from exc
        admin = await self.admins.get(admin_id)
        if admin is None or not admin.is_active:
            raise AppError(ErrorCode.UNAUTHORIZED, "Invalid or expired token", 401)
        return admin

    async def _issue(self, admin_id: uuid.UUID, now: datetime) -> TokenPair:
        ttl = timedelta(minutes=self.settings.admin_jwt_access_ttl_min)
        refresh = generate_token()
        await self.admins.add_refresh_token(
            AdminRefreshToken(
                admin_id=admin_id,
                token_hash=hash_token(refresh),
                expires_at=now + timedelta(days=self.settings.admin_refresh_ttl_days),
            )
        )
        return TokenPair(
            access_token=create_admin_jwt(admin_id, "access", ttl),
            refresh_token=refresh,
            expires_in=int(ttl.total_seconds()),
        )

    async def _register_failure(self, admin: Admin, now: datetime, stage: str) -> None:
        admin.failed_login_count += 1
        if admin.failed_login_count >= self.settings.admin_max_failed_logins:
            admin.locked_until = now + timedelta(minutes=self.settings.admin_lockout_minutes)
            admin.failed_login_count = 0
            await self.audit.add("admin.locked", target_type="admin", target_id=str(admin.id))
        await self.audit.add("admin.login_failed", target_type="admin", target_id=str(admin.id), meta={"stage": stage})
        await self.session.commit()
