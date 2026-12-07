"""Anonymous device identity endpoints (no user login)."""

from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response, status

from app.api.deps import (
    CacheDep,
    DbSession,
    DeviceDep,
    NodeFactoryDep,
    attestation_dep,
    client_ip,
)
from app.core.config import get_settings
from app.core.rate_limit import limiter, register_limit
from app.schemas.device import ChallengeResponse, DeviceMeResponse, DeviceRegisterRequest, DeviceTokenResponse
from app.services.app_config_service import AppConfigService
from app.services.attestation_service import AttestationService, issue_challenge
from app.services.device_service import DeviceService

router = APIRouter(prefix="/devices", tags=["devices"])


@router.post("/challenge", response_model=ChallengeResponse)
@limiter.limit(register_limit)
async def create_challenge(request: Request, cache: CacheDep) -> ChallengeResponse:
    """One-time nonce to bind into Play Integrity / App Attest before registering."""
    ttl = get_settings().attestation_challenge_ttl_sec
    return ChallengeResponse(challenge=await issue_challenge(cache, ttl), expires_in=ttl)


@router.post("/register", response_model=DeviceTokenResponse, status_code=status.HTTP_201_CREATED)
@limiter.limit(register_limit)
async def register_device(
    request: Request,
    body: DeviceRegisterRequest,
    db: DbSession,
    cache: CacheDep,
    attestation: Annotated[AttestationService, Depends(attestation_dep)],
) -> DeviceTokenResponse:
    """Register silently on first launch. The token is returned once; only its hash is stored."""
    min_version = await AppConfigService(db, cache).min_supported_version()
    result = await DeviceService(db, cache, attestation=attestation).register(body, client_ip(request), min_version)
    return DeviceTokenResponse(device_id=result.device.id, device_token=result.token, tier=result.device.tier)


@router.post("/rotate-token", response_model=DeviceTokenResponse)
async def rotate_token(device: DeviceDep, db: DbSession, cache: CacheDep) -> DeviceTokenResponse:
    """Issue a new device token; the old one stops working immediately."""
    service = DeviceService(db, cache)
    token = await service.rotate_token(device.id)
    me = await service.me(device.id)
    return DeviceTokenResponse(device_id=device.id, device_token=token, tier=me.tier)


@router.get("/me", response_model=DeviceMeResponse)
async def get_me(device: DeviceDep, db: DbSession, cache: CacheDep) -> DeviceMeResponse:
    """Tier, entitlement expiry, limits and linked device count."""
    return await DeviceService(db, cache).me(device.id)


@router.delete("/me", status_code=status.HTTP_204_NO_CONTENT)
async def delete_me(device: DeviceDep, db: DbSession, cache: CacheDep, nodes: NodeFactoryDep) -> Response:
    """Revoke all peers and delete all data for this device."""
    await DeviceService(db, cache, node_factory=nodes).delete(device.id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
