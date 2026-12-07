"""VPN servers (nodes) and WireGuard peers."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import BigInteger, Boolean, ForeignKey, Index, Integer, String, Uuid, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import TimestampedBase, UTCDateTime
from app.models.enums import ServerStatus, enum_column


class Server(TimestampedBase):
    """A VPN node running WireGuard plus the node agent."""

    __tablename__ = "servers"

    name: Mapped[str] = mapped_column(String(64), nullable=False)
    country_code: Mapped[str] = mapped_column(String(2), nullable=False, index=True)
    city: Mapped[str] = mapped_column(String(64), nullable=False)
    hostname: Mapped[str] = mapped_column(String(255), nullable=False)
    public_ip: Mapped[str] = mapped_column(String(45), nullable=False)
    wg_port: Mapped[int] = mapped_column(Integer, default=51820, nullable=False)
    wg_public_key: Mapped[str] = mapped_column(String(44), nullable=False)
    subnet: Mapped[str] = mapped_column(String(43), nullable=False)
    ipv6_subnet: Mapped[str | None] = mapped_column(String(43))
    dns: Mapped[str] = mapped_column(String(255), nullable=False)
    mtu: Mapped[int | None] = mapped_column(Integer)
    agent_url: Mapped[str] = mapped_column(String(255), nullable=False)
    agent_api_key_encrypted: Mapped[str] = mapped_column(String(512), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    is_premium: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    capacity: Mapped[int] = mapped_column(Integer, default=250, nullable=False)
    current_load: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    health_failures: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    last_health_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    status: Mapped[ServerStatus] = mapped_column(
        enum_column(ServerStatus, "server_status"), default=ServerStatus.OFFLINE, nullable=False
    )

    @property
    def load_percent(self) -> int:
        """Load as a percentage of capacity (0-100)."""
        if self.capacity <= 0:
            return 100
        return min(100, round(self.current_load * 100 / self.capacity))


class Peer(TimestampedBase):
    """A WireGuard peer for one device on one server."""

    __tablename__ = "peers"
    __table_args__ = (
        Index(
            "uq_peers_server_ip_active",
            "server_id",
            "assigned_ip",
            unique=True,
            postgresql_where=text("is_active"),
            sqlite_where=text("is_active = 1"),
        ),
        Index(
            "uq_peers_device_server_active",
            "device_id",
            "server_id",
            unique=True,
            postgresql_where=text("is_active"),
            sqlite_where=text("is_active = 1"),
        ),
        Index(
            "uq_peers_public_key_active",
            "public_key",
            unique=True,
            postgresql_where=text("is_active"),
            sqlite_where=text("is_active = 1"),
        ),
    )

    device_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("devices.id", ondelete="CASCADE"), nullable=False, index=True
    )
    server_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("servers.id", ondelete="CASCADE"), nullable=False, index=True
    )
    public_key: Mapped[str] = mapped_column(String(44), nullable=False)
    private_key_encrypted: Mapped[str | None] = mapped_column(String(512))
    assigned_ip: Mapped[str] = mapped_column(String(45), nullable=False)
    assigned_ip6: Mapped[str | None] = mapped_column(String(45))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False, index=True)
    last_handshake_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    last_connected_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    session_expires_at: Mapped[datetime | None] = mapped_column(UTCDateTime, index=True)
    rx_bytes: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)
    tx_bytes: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(UTCDateTime)

    server: Mapped[Server] = relationship(lazy="joined")
