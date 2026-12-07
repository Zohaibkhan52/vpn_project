"""Server list and admin server schemas."""

from __future__ import annotations

import ipaddress
import uuid
from datetime import datetime

from pydantic import AnyHttpUrl, BaseModel, ConfigDict, Field, field_validator

from app.models.enums import ServerStatus


class ServerPublic(BaseModel):
    """Server as shown to the app."""

    id: uuid.UUID
    name: str
    country_code: str
    city: str
    load: int = Field(description="Load percentage 0-100")
    is_premium: bool
    locked: bool = Field(description="True if the device's tier cannot use this server")


class ServerListResponse(BaseModel):
    """Server list."""

    servers: list[ServerPublic]


class ServerCreate(BaseModel):
    """Admin: register a server. Public key / subnet / port are fetched from the node agent."""

    name: str = Field(min_length=1, max_length=64)
    country_code: str = Field(pattern=r"^[A-Z]{2}$")
    city: str = Field(min_length=1, max_length=64)
    hostname: str = Field(min_length=1, max_length=255)
    public_ip: str
    agent_url: AnyHttpUrl
    agent_api_key: str = Field(min_length=32, max_length=256)
    dns: str | None = Field(default=None, max_length=255)
    mtu: int | None = Field(default=None, ge=1180, le=1500)
    ipv6_subnet: str | None = None
    is_premium: bool = False
    is_active: bool = True
    capacity: int = Field(default=250, ge=1, le=65000)

    @field_validator("public_ip")
    @classmethod
    def _ip(cls, v: str) -> str:
        return str(ipaddress.ip_address(v))

    @field_validator("ipv6_subnet")
    @classmethod
    def _v6(cls, v: str | None) -> str | None:
        if v is None:
            return None
        net = ipaddress.ip_network(v, strict=True)
        if net.version != 6:
            raise ValueError("must be an IPv6 network")
        return str(net)


class ServerUpdate(BaseModel):
    """Admin: partial update."""

    name: str | None = Field(default=None, min_length=1, max_length=64)
    country_code: str | None = Field(default=None, pattern=r"^[A-Z]{2}$")
    city: str | None = Field(default=None, min_length=1, max_length=64)
    hostname: str | None = None
    public_ip: str | None = None
    agent_url: AnyHttpUrl | None = None
    agent_api_key: str | None = Field(default=None, min_length=32, max_length=256)
    dns: str | None = None
    mtu: int | None = Field(default=None, ge=1180, le=1500)
    is_premium: bool | None = None
    is_active: bool | None = None
    capacity: int | None = Field(default=None, ge=1, le=65000)
    status: ServerStatus | None = Field(default=None, description="Set 'maintenance' to drain")

    @field_validator("public_ip")
    @classmethod
    def _ip(cls, v: str | None) -> str | None:
        return None if v is None else str(ipaddress.ip_address(v))


class ServerAdmin(BaseModel):
    """Admin view of a server (never includes the agent key)."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    country_code: str
    city: str
    hostname: str
    public_ip: str
    wg_port: int
    wg_public_key: str
    subnet: str
    ipv6_subnet: str | None
    dns: str
    mtu: int | None
    agent_url: str
    is_active: bool
    is_premium: bool
    capacity: int
    current_load: int
    status: ServerStatus
    last_health_at: datetime | None
    created_at: datetime


class SyncResult(BaseModel):
    """Result of a DB↔node reconcile."""

    added: int
    removed: int
    node_peers: int
    db_peers: int
