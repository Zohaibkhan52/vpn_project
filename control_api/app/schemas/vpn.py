"""VPN connect/disconnect schemas."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator

from app.core.security import is_valid_wg_key


class ConnectRequest(BaseModel):
    """Connect to a server (or 'auto' for the recommended one)."""

    server_id: uuid.UUID | Literal["auto"]
    client_public_key: str | None = Field(default=None, description="Base64 X25519 public key")

    @field_validator("client_public_key")
    @classmethod
    def _key(cls, v: str | None) -> str | None:
        if v is not None and not is_valid_wg_key(v):
            raise ValueError("client_public_key must be base64 of 32 bytes")
        return v


class ServerRef(BaseModel):
    """Short server reference."""

    id: uuid.UUID
    name: str
    country_code: str


class ConnectResponse(BaseModel):
    """WireGuard config. `PrivateKey = __CLIENT__` must be replaced on device in client-keys mode."""

    peer_id: uuid.UUID
    server: ServerRef
    session_expires_at: datetime | None
    config: str


class DisconnectRequest(BaseModel):
    """Optional peer to end; otherwise all sessions of the device end."""

    peer_id: uuid.UUID | None = None
