"""Plans and store purchases (no accounts: purchases are linked to devices)."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response, status

from app.api.deps import (
    CacheDep,
    DbSession,
    DeviceDep,
    NodeFactoryDep,
    apple_billing_dep,
    google_billing_dep,
)
from app.core.rate_limit import device_key, limiter, purchase_limit
from app.repositories import PlanRepository
from app.schemas.purchase import AppleVerifyRequest, EntitlementOut, GoogleVerifyRequest, PlanOut, RestoreRequest
from app.services.purchase_service import PurchaseService
from app.services.store_billing import AppleBilling, GoogleBilling

router = APIRouter(tags=["purchases"])
GoogleDep = Annotated[GoogleBilling, Depends(google_billing_dep)]
AppleDep = Annotated[AppleBilling, Depends(apple_billing_dep)]


def _service(
    db: DbSession, cache: CacheDep, google: GoogleDep, apple: AppleDep, nodes: NodeFactoryDep
) -> PurchaseService:
    return PurchaseService(db, cache, google, apple, node_factory=nodes)


ServiceDep = Annotated[PurchaseService, Depends(_service)]


@router.get("/plans", response_model=list[PlanOut])
async def list_plans(db: DbSession) -> list[PlanOut]:
    """Available plans."""
    return [PlanOut.model_validate(p) for p in await PlanRepository(db).list_active()]


@router.post("/purchases/google/verify", response_model=EntitlementOut)
@limiter.limit(purchase_limit, key_func=device_key)
async def verify_google(
    request: Request, body: GoogleVerifyRequest, device: DeviceDep, service: ServiceDep
) -> EntitlementOut:
    """Verify a Google Play subscription, link it to this device and acknowledge it."""
    return await service.verify_google(device.id, body.product_id, body.purchase_token)


@router.post("/purchases/apple/verify", response_model=EntitlementOut)
@limiter.limit(purchase_limit, key_func=device_key)
async def verify_apple(
    request: Request, body: AppleVerifyRequest, device: DeviceDep, service: ServiceDep
) -> EntitlementOut:
    """Verify a StoreKit 2 signed transaction and link it to this device."""
    return await service.verify_apple(device.id, body.signed_transaction)


@router.post("/purchases/restore", response_model=EntitlementOut)
@limiter.limit(purchase_limit, key_func=device_key)
async def restore(request: Request, body: RestoreRequest, device: DeviceDep, service: ServiceDep) -> EntitlementOut:
    """Re-link an existing subscription to this install (409 DEVICE_LIMIT_REACHED when full)."""
    if body.store == "google_play":
        assert body.google is not None
        return await service.verify_google(device.id, body.google.product_id, body.google.purchase_token)
    assert body.apple is not None
    return await service.verify_apple(device.id, body.apple.signed_transaction)


@router.post("/purchases/unlink-device/{device_id}", status_code=status.HTTP_204_NO_CONTENT)
async def unlink_device(device_id: uuid.UUID, device: DeviceDep, service: ServiceDep) -> Response:
    """Free a slot on a subscription shared with the calling device."""
    await service.unlink(device.id, device_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
