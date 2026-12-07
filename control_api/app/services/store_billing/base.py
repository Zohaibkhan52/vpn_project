"""Store-neutral purchase representation and interfaces (mockable in tests)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

from app.models.enums import EntitlementStatus, Store


class StoreVerificationError(Exception):
    """The store rejected the purchase or its signature is invalid."""


@dataclass(slots=True)
class StorePurchase:
    """Authoritative subscription state as reported by a store."""

    store: Store
    product_id: str
    status: EntitlementStatus
    expires_at: datetime | None
    auto_renew: bool
    original_transaction_id: str | None = None
    purchase_token: str | None = None
    linked_purchase_token: str | None = None
    needs_acknowledgement: bool = False


@dataclass(slots=True)
class StoreNotification:
    """A verified server-to-server notification."""

    event_id: str
    event_type: str
    purchase: StorePurchase | None


class GoogleBilling(Protocol):
    """Google Play Developer API operations we depend on."""

    async def get_subscription(self, purchase_token: str) -> StorePurchase: ...
    async def acknowledge(self, product_id: str, purchase_token: str) -> None: ...
    async def verify_push(self, authorization: str | None) -> None: ...


class AppleBilling(Protocol):
    """App Store operations we depend on."""

    async def verify_transaction(self, signed_transaction: str) -> StorePurchase: ...
    async def parse_notification(self, signed_payload: str) -> StoreNotification: ...
