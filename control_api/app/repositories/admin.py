"""Admins, refresh tokens, audit log and app settings."""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from datetime import datetime
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Admin, AdminRefreshToken, AppSetting, AuditLog


class AdminRepository:
    """Queries on `admins` and `admin_refresh_tokens`."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get(self, admin_id: uuid.UUID) -> Admin | None:
        """Admin by id."""
        return await self.session.get(Admin, admin_id)

    async def get_by_email(self, email: str) -> Admin | None:
        """Admin by (normalised) email."""
        return await self.session.scalar(select(Admin).where(Admin.email == email.strip().lower()))

    async def add(self, admin: Admin) -> Admin:
        """Insert an admin."""
        self.session.add(admin)
        await self.session.flush()
        return admin

    async def add_refresh_token(self, token: AdminRefreshToken) -> None:
        """Insert a refresh token."""
        self.session.add(token)
        await self.session.flush()

    async def get_refresh_token(self, token_hash: str) -> AdminRefreshToken | None:
        """Refresh token by hash (locked for update on Postgres)."""
        stmt = select(AdminRefreshToken).where(AdminRefreshToken.token_hash == token_hash).with_for_update()
        return await self.session.scalar(stmt)

    async def revoke_all_refresh_tokens(self, admin_id: uuid.UUID, now: datetime) -> None:
        """Revoke every live refresh token for an admin (logout everywhere / reuse detection)."""
        await self.session.execute(
            update(AdminRefreshToken)
            .where(AdminRefreshToken.admin_id == admin_id, AdminRefreshToken.revoked_at.is_(None))
            .values(revoked_at=now)
        )


class AuditRepository:
    """Append-only audit log."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def add(
        self,
        action: str,
        *,
        actor_admin_id: uuid.UUID | None = None,
        target_type: str | None = None,
        target_id: str | None = None,
        meta: dict[str, Any] | None = None,
    ) -> None:
        """Record an audit entry (flushed with the surrounding transaction)."""
        self.session.add(
            AuditLog(
                action=action,
                actor_admin_id=actor_admin_id,
                target_type=target_type,
                target_id=target_id,
                meta=meta or {},
            )
        )

    async def recent(self, limit: int = 100) -> Sequence[AuditLog]:
        """Most recent entries."""
        stmt = select(AuditLog).order_by(AuditLog.created_at.desc()).limit(limit)
        return (await self.session.scalars(stmt)).all()


class AppSettingRepository:
    """Key/value settings."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get(self, key: str) -> dict[str, Any] | None:
        """Value for key."""
        row = await self.session.scalar(select(AppSetting).where(AppSetting.key == key))
        return dict(row.value) if row else None

    async def put(self, key: str, value: dict[str, Any]) -> None:
        """Insert or replace a value."""
        row = await self.session.scalar(select(AppSetting).where(AppSetting.key == key))
        if row is None:
            self.session.add(AppSetting(key=key, value=value))
        else:
            row.value = value
        await self.session.flush()
