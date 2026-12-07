"""Google Play Developer API (subscriptionsv2) and Pub/Sub push authentication."""

from __future__ import annotations

import asyncio
import re
from datetime import UTC, datetime
from typing import Any
from urllib.parse import quote

import httpx
import structlog

from app.core.config import Settings, get_settings
from app.models.enums import EntitlementStatus, Store
from app.services.store_billing.base import StorePurchase, StoreVerificationError

log = structlog.get_logger(__name__)
API = "https://androidpublisher.googleapis.com/androidpublisher/v3/applications"
SCOPE = "https://www.googleapis.com/auth/androidpublisher"

_STATE_MAP = {
    "SUBSCRIPTION_STATE_ACTIVE": EntitlementStatus.ACTIVE,
    "SUBSCRIPTION_STATE_CANCELED": EntitlementStatus.ACTIVE,  # cancelled = no renewal; access until expiry
    "SUBSCRIPTION_STATE_IN_GRACE_PERIOD": EntitlementStatus.GRACE,
    "SUBSCRIPTION_STATE_ON_HOLD": EntitlementStatus.EXPIRED,
    "SUBSCRIPTION_STATE_PAUSED": EntitlementStatus.EXPIRED,
    "SUBSCRIPTION_STATE_EXPIRED": EntitlementStatus.EXPIRED,
    "SUBSCRIPTION_STATE_PENDING_PURCHASE_CANCELED": EntitlementStatus.EXPIRED,
}


def parse_rfc3339(value: str) -> datetime:
    """Parse Google RFC 3339 timestamps (which may carry nanoseconds)."""
    value = re.sub(r"(\.\d{6})\d+", r"\1", value.replace("Z", "+00:00"))
    return datetime.fromisoformat(value)


def map_subscription(data: dict[str, Any], purchase_token: str) -> StorePurchase:
    """Convert a SubscriptionPurchaseV2 resource to a StorePurchase."""
    state = data.get("subscriptionState", "")
    if state in ("SUBSCRIPTION_STATE_PENDING", "SUBSCRIPTION_STATE_UNSPECIFIED", ""):
        raise StoreVerificationError(f"subscription not usable: {state or 'unknown'}")
    items = data.get("lineItems") or []
    if not items:
        raise StoreVerificationError("subscription has no line items")
    item = max(
        items,
        key=lambda li: parse_rfc3339(li["expiryTime"]) if li.get("expiryTime") else datetime.min.replace(tzinfo=UTC),
    )
    expires = parse_rfc3339(item["expiryTime"]) if item.get("expiryTime") else None
    return StorePurchase(
        store=Store.GOOGLE_PLAY,
        product_id=str(item.get("productId", "")),
        status=_STATE_MAP.get(state, EntitlementStatus.EXPIRED),
        expires_at=expires,
        auto_renew=bool(item.get("autoRenewingPlan", {}).get("autoRenewEnabled", False)),
        purchase_token=purchase_token,
        linked_purchase_token=data.get("linkedPurchaseToken"),
        needs_acknowledgement=data.get("acknowledgementState") == "ACKNOWLEDGEMENT_STATE_PENDING",
    )


class GooglePlayClient:
    """Real Google Play client using a service account."""

    def __init__(self, settings: Settings | None = None, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self.settings = settings or get_settings()
        self._transport = transport
        self._credentials: Any = None

    async def _token(self) -> str:
        from google.auth.transport.requests import Request
        from google.oauth2 import service_account

        def _refresh() -> str:
            if self._credentials is None:
                self._credentials = service_account.Credentials.from_service_account_file(  # type: ignore[no-untyped-call]
                    self.settings.google_service_account_json_path, scopes=[SCOPE]
                )
            if not self._credentials.valid:
                self._credentials.refresh(Request())
            return str(self._credentials.token)

        return await asyncio.to_thread(_refresh)

    async def _call(self, method: str, url: str) -> dict[str, Any]:
        headers = {"Authorization": f"Bearer {await self._token()}"}
        async with httpx.AsyncClient(timeout=10, transport=self._transport) as client:
            resp = await client.request(method, url, headers=headers)
        if resp.status_code in (400, 404, 410):
            raise StoreVerificationError(f"google rejected purchase ({resp.status_code})")
        resp.raise_for_status()
        return resp.json() if resp.content else {}

    async def get_subscription(self, purchase_token: str) -> StorePurchase:
        """Fetch the authoritative subscription state."""
        pkg = self.settings.google_play_package_name
        url = f"{API}/{pkg}/purchases/subscriptionsv2/tokens/{quote(purchase_token, safe='')}"
        return map_subscription(await self._call("GET", url), purchase_token)

    async def acknowledge(self, product_id: str, purchase_token: str) -> None:
        """Acknowledge a purchase (required within 3 days or Google refunds it)."""
        pkg = self.settings.google_play_package_name
        url = (
            f"{API}/{pkg}/purchases/subscriptions/{quote(product_id, safe='')}"
            f"/tokens/{quote(purchase_token, safe='')}:acknowledge"
        )
        await self._call("POST", url)

    async def verify_push(self, authorization: str | None) -> None:
        """Verify the Pub/Sub push OIDC token (audience + service-account email)."""
        if not authorization or not authorization.lower().startswith("bearer "):
            raise StoreVerificationError("missing push token")
        if not self.settings.google_pubsub_audience:
            raise StoreVerificationError("GOOGLE_PUBSUB_AUDIENCE not configured")
        token = authorization.split(" ", 1)[1]
        from google.auth.transport.requests import Request
        from google.oauth2 import id_token

        def _verify() -> dict[str, Any]:
            request = Request()
            claims = id_token.verify_oauth2_token(  # type: ignore[no-untyped-call]
                token, request, audience=self.settings.google_pubsub_audience
            )
            return dict(claims)

        try:
            claims = await asyncio.to_thread(_verify)
        except Exception as exc:
            raise StoreVerificationError("invalid push token") from exc
        expected = self.settings.google_pubsub_service_account_email
        if expected and (claims.get("email") != expected or not claims.get("email_verified")):
            raise StoreVerificationError("push token from unexpected sender")
