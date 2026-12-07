"""Node agent HTTP API (reachable only from the control API; X-Agent-Key required)."""

from __future__ import annotations

import hmac
import time
from typing import Annotated, Any

import psutil
from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response, status
from pydantic import BaseModel, Field

from app.config import AgentSettings, get_settings
from app.wireguard import ValidationError, WireGuard, WireGuardError, peer_to_dict

_BOOT = time.time()


def get_wg(request: Request) -> WireGuard:
    """WireGuard manager stored on app state."""
    wg: WireGuard = request.app.state.wg
    return wg


def verify_agent_key(
    settings: Annotated[AgentSettings, Depends(get_settings)],
    x_agent_key: Annotated[str | None, Header()] = None,
) -> None:
    """Constant-time API key check."""
    if not x_agent_key or not hmac.compare_digest(x_agent_key.encode(), settings.api_key.encode()):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "invalid agent key")


router = APIRouter(dependencies=[Depends(verify_agent_key)])
WG = Annotated[WireGuard, Depends(get_wg)]


class PeerIn(BaseModel):
    """Peer to add."""

    public_key: str = Field(min_length=44, max_length=44)
    allowed_ip: str = Field(max_length=15)
    allowed_ip6: str | None = Field(default=None, max_length=45)
    rate_limit_mbps: int | None = Field(default=None, ge=1, le=10000)


def _fail(exc: Exception) -> HTTPException:
    if isinstance(exc, ValidationError):
        return HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(exc))
    return HTTPException(status.HTTP_500_INTERNAL_SERVER_ERROR, "wireguard command failed")


@router.get("/health")
def health(wg: WG) -> dict[str, Any]:
    """WireGuard status, peer count, CPU/RAM, uptime."""
    up = wg.is_up()
    peers = len(wg.peers()) if up else 0
    return {
        "wireguard_up": up,
        "peer_count": peers,
        "cpu_percent": psutil.cpu_percent(interval=None),
        "memory_percent": psutil.virtual_memory().percent,
        "uptime_sec": int(time.time() - psutil.boot_time()),
        "agent_uptime_sec": int(time.time() - _BOOT),
    }


@router.get("/info")
def info(wg: WG, settings: Annotated[AgentSettings, Depends(get_settings)]) -> dict[str, Any]:
    """Server public key, listen port and subnets."""
    try:
        return {
            "public_key": wg.public_key(),
            "listen_port": wg.listen_port(),
            "subnet": settings.subnet,
            "subnet6": settings.subnet6 or None,
        }
    except (WireGuardError, ValidationError) as exc:
        raise _fail(exc) from exc


@router.get("/peers")
def list_peers(wg: WG) -> dict[str, Any]:
    """Parsed `wg show dump`."""
    try:
        return {"peers": [peer_to_dict(p) for p in wg.peers()]}
    except WireGuardError as exc:
        raise _fail(exc) from exc


@router.post("/peers", status_code=status.HTTP_200_OK)
def add_peer(body: PeerIn, wg: WG) -> dict[str, str]:
    """Add/update a peer (idempotent)."""
    try:
        wg.add_peer(body.public_key, body.allowed_ip, body.allowed_ip6, body.rate_limit_mbps)
    except (WireGuardError, ValidationError) as exc:
        raise _fail(exc) from exc
    return {"status": "ok"}


@router.delete("/peers/{public_key:path}", status_code=status.HTTP_204_NO_CONTENT)
def remove_peer(public_key: str, wg: WG) -> Response:
    """Remove a peer (idempotent)."""
    try:
        wg.remove_peer(public_key)
    except (WireGuardError, ValidationError) as exc:
        raise _fail(exc) from exc
    return Response(status_code=status.HTTP_204_NO_CONTENT)
