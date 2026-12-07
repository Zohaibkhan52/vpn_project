"""Server and peer persistence."""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Peer, Server
from app.models.enums import ServerStatus


class ServerRepository:
    """Queries on `servers`."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get(self, server_id: uuid.UUID) -> Server | None:
        """Server by id."""
        return await self.session.get(Server, server_id)

    async def add(self, server: Server) -> Server:
        """Insert a server."""
        self.session.add(server)
        await self.session.flush()
        return server

    async def delete(self, server: Server) -> None:
        """Delete a server (cascades to peers)."""
        await self.session.delete(server)
        await self.session.flush()

    async def list_all(self) -> Sequence[Server]:
        """Every server (admin)."""
        return (await self.session.scalars(select(Server).order_by(Server.country_code, Server.name))).all()

    async def list_enabled(self) -> Sequence[Server]:
        """Servers enabled by an admin (any health status) — for health checks."""
        return (await self.session.scalars(select(Server).where(Server.is_active))).all()

    async def list_online(self) -> Sequence[Server]:
        """Servers visible to apps: enabled and online."""
        stmt = (
            select(Server)
            .where(Server.is_active, Server.status == ServerStatus.ONLINE)
            .order_by(Server.country_code, Server.name)
        )
        return (await self.session.scalars(stmt)).all()


class PeerRepository:
    """Queries on `peers`."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get(self, peer_id: uuid.UUID) -> Peer | None:
        """Peer by id."""
        return await self.session.get(Peer, peer_id)

    async def add(self, peer: Peer) -> Peer:
        """Insert a peer."""
        self.session.add(peer)
        await self.session.flush()
        return peer

    async def get_active(self, device_id: uuid.UUID, server_id: uuid.UUID) -> Peer | None:
        """The active peer for a device on a server."""
        stmt = select(Peer).where(Peer.device_id == device_id, Peer.server_id == server_id, Peer.is_active)
        return await self.session.scalar(stmt)

    async def list_active_for_device(self, device_id: uuid.UUID) -> Sequence[Peer]:
        """Active peers of a device."""
        stmt = select(Peer).where(Peer.device_id == device_id, Peer.is_active)
        return (await self.session.scalars(stmt)).all()

    async def count_active_for_device(self, device_id: uuid.UUID) -> int:
        """Number of active peers of a device."""
        stmt = select(func.count(Peer.id)).where(Peer.device_id == device_id, Peer.is_active)
        return int(await self.session.scalar(stmt) or 0)

    async def list_active_for_server(self, server_id: uuid.UUID) -> Sequence[Peer]:
        """Active peers on a server."""
        stmt = select(Peer).where(Peer.server_id == server_id, Peer.is_active)
        return (await self.session.scalars(stmt)).all()

    async def count_active_for_server(self, server_id: uuid.UUID) -> int:
        """Number of active peers on a server."""
        stmt = select(func.count(Peer.id)).where(Peer.server_id == server_id, Peer.is_active)
        return int(await self.session.scalar(stmt) or 0)

    async def used_ips(self, server_id: uuid.UUID) -> set[str]:
        """IPv4 addresses held by active peers on a server."""
        stmt = select(Peer.assigned_ip).where(Peer.server_id == server_id, Peer.is_active)
        return set((await self.session.scalars(stmt)).all())

    async def list_session_expired(self, now: datetime, limit: int = 500) -> Sequence[Peer]:
        """Active peers whose free session has ended."""
        stmt = (
            select(Peer)
            .where(Peer.is_active, Peer.session_expires_at.is_not(None), Peer.session_expires_at <= now)
            .limit(limit)
        )
        return (await self.session.scalars(stmt)).all()

    async def list_stale(self, before: datetime, limit: int = 500) -> Sequence[Peer]:
        """Active peers with no handshake (or creation, if never) since `before`."""
        stmt = (
            select(Peer)
            .where(Peer.is_active, func.coalesce(Peer.last_handshake_at, Peer.created_at) < before)
            .limit(limit)
        )
        return (await self.session.scalars(stmt)).all()

    async def active_counts_by_server(self) -> dict[uuid.UUID, int]:
        """Active peer counts grouped by server."""
        stmt = select(Peer.server_id, func.count(Peer.id)).where(Peer.is_active).group_by(Peer.server_id)
        return {sid: int(n) for sid, n in (await self.session.execute(stmt)).all()}
