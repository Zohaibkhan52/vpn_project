"""VPN connect / disconnect / peer revoke."""

import uuid

from fastapi import APIRouter, Request, Response, status

from app.api.deps import CacheDep, DbSession, DeviceDep, NodeFactoryDep
from app.core.rate_limit import connect_limit, device_key, limiter
from app.schemas.vpn import ConnectRequest, ConnectResponse, DisconnectRequest
from app.services.peer_service import PeerService

router = APIRouter(prefix="/vpn", tags=["vpn"])


@router.post("/connect", response_model=ConnectResponse)
@limiter.limit(connect_limit, key_func=device_key)
async def connect(
    request: Request,
    body: ConnectRequest,
    device: DeviceDep,
    db: DbSession,
    cache: CacheDep,
    nodes: NodeFactoryDep,
) -> ConnectResponse:
    """Check access, find/create the peer, push it to the node and return the WireGuard config."""
    return await PeerService(db, cache, node_factory=nodes).connect(device.id, body)


@router.post("/disconnect", status_code=status.HTTP_204_NO_CONTENT)
async def disconnect(
    body: DisconnectRequest, device: DeviceDep, db: DbSession, cache: CacheDep, nodes: NodeFactoryDep
) -> Response:
    """Mark the session as ended (free-tier time accounting). The peer is kept for fast reconnect."""
    await PeerService(db, cache, node_factory=nodes).disconnect(device.id, body.peer_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.delete("/peers/{peer_id}", status_code=status.HTTP_204_NO_CONTENT)
async def revoke_peer(
    peer_id: uuid.UUID, device: DeviceDep, db: DbSession, cache: CacheDep, nodes: NodeFactoryDep
) -> Response:
    """Revoke one of this device's peers on the node and in the DB."""
    await PeerService(db, cache, node_factory=nodes).revoke_owned(device.id, peer_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
