"""Store server-to-server notifications."""

from typing import Annotated, Any

from fastapi import APIRouter, Body, Depends, Request

from app.api.deps import CacheDep, DbSession, NodeFactoryDep, apple_billing_dep, google_billing_dep
from app.core.exceptions import AppError, ErrorCode
from app.core.rate_limit import limiter
from app.services.purchase_service import PurchaseService
from app.services.store_billing import AppleBilling, GoogleBilling, StoreVerificationError

router = APIRouter(prefix="/webhooks", tags=["webhooks"])


@router.post("/google")
@limiter.exempt
async def google_rtdn(
    request: Request,
    body: Annotated[dict[str, Any], Body()],
    db: DbSession,
    cache: CacheDep,
    nodes: NodeFactoryDep,
    google: Annotated[GoogleBilling, Depends(google_billing_dep)],
    apple: Annotated[AppleBilling, Depends(apple_billing_dep)],
) -> dict[str, str]:
    """Google Play Real-time Developer Notifications via authenticated Pub/Sub push."""
    try:
        await google.verify_push(request.headers.get("authorization"))
    except StoreVerificationError as exc:
        raise AppError(ErrorCode.UNAUTHORIZED, "Invalid push authentication", 401) from exc
    result = await PurchaseService(db, cache, google, apple, node_factory=nodes).handle_google_push(body)
    return {"status": result}


@router.post("/apple")
@limiter.exempt
async def apple_notifications(
    request: Request,
    body: Annotated[dict[str, Any], Body()],
    db: DbSession,
    cache: CacheDep,
    nodes: NodeFactoryDep,
    google: Annotated[GoogleBilling, Depends(google_billing_dep)],
    apple: Annotated[AppleBilling, Depends(apple_billing_dep)],
) -> dict[str, str]:
    """App Store Server Notifications v2 (`{"signedPayload": "<JWS>"}`), verified by signature."""
    signed = body.get("signedPayload")
    if not isinstance(signed, str) or not signed:
        raise AppError(ErrorCode.VALIDATION_ERROR, "signedPayload required", 400)
    result = await PurchaseService(db, cache, google, apple, node_factory=nodes).handle_apple_notification(signed)
    return {"status": result}
