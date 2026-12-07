"""Purchase verification, restore, unlinking and store webhooks (idempotent)."""

from __future__ import annotations

import base64
import binascii
import json
import uuid
from datetime import UTC, datetime
from typing import Any

import structlog
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.cache import Cache
from app.core.config import Settings, get_settings
from app.core.exceptions import AppError, ErrorCode, not_found
from app.core.security import hash_token
from app.models import Device, Entitlement
from app.models.enums import EntitlementStatus, Platform, Store
from app.repositories import DeviceRepository, EntitlementRepository, PlanRepository, WebhookEventRepository
from app.schemas.purchase import EntitlementOut
from app.services.entitlement_service import EntitlementService, is_live
from app.services.peer_service import PeerService
from app.services.server_service import NodeClientFactory, default_node_client
from app.services.store_billing import AppleBilling, GoogleBilling, StorePurchase, StoreVerificationError

log = structlog.get_logger(__name__)

# Google RTDN notification types that are purely informational for us still trigger a re-fetch.
GOOGLE_VOIDED = "voided"


class PurchaseService:
    """Links store purchases to anonymous devices."""

    def __init__(
        self,
        session: AsyncSession,
        cache: Cache,
        google: GoogleBilling,
        apple: AppleBilling,
        settings: Settings | None = None,
        node_factory: NodeClientFactory = default_node_client,
    ) -> None:
        self.session = session
        self.cache = cache
        self.google = google
        self.apple = apple
        self.settings = settings or get_settings()
        self.entitlements = EntitlementRepository(session)
        self.plans = PlanRepository(session)
        self.devices = DeviceRepository(session)
        self.webhooks = WebhookEventRepository(session)
        self.ent_service = EntitlementService(session, self.settings)
        self.peer_service = PeerService(session, cache, self.settings, node_factory)

    # ---------------------------------------------------------------- upsert
    async def upsert(self, purchase: StorePurchase) -> Entitlement:
        """Create or update the entitlement for a store purchase (idempotent)."""
        now = datetime.now(UTC)
        ent: Entitlement | None
        if purchase.store == Store.GOOGLE_PLAY:
            assert purchase.purchase_token
            token_hash = hash_token(purchase.purchase_token)
            ent = await self.entitlements.get_by_purchase_token_hash(token_hash)
            platform = Platform.ANDROID
        else:
            assert purchase.original_transaction_id
            token_hash = None
            ent = await self.entitlements.get_by_original_transaction_id(purchase.original_transaction_id)
            platform = Platform.IOS
        plan = await self.plans.get_by_product(platform, purchase.product_id)
        if plan is None:
            raise AppError(ErrorCode.INVALID_PURCHASE, "Unknown product", 400)
        if ent is None:
            ent = Entitlement(
                store=purchase.store,
                product_id=purchase.product_id,
                original_transaction_id=purchase.original_transaction_id,
                purchase_token_hash=token_hash,
                status=purchase.status,
                plan_id=plan.id,
            )
            await self.entitlements.add(ent)
        ent.product_id = purchase.product_id
        ent.plan_id = plan.id
        ent.status = purchase.status
        ent.expires_at = purchase.expires_at
        ent.auto_renew = purchase.auto_renew
        ent.last_verified_at = now
        await self.session.flush()
        await self.session.refresh(ent, ["plan"])

        # Google upgrade/downgrade/resubscribe: the new token supersedes `linkedPurchaseToken`.
        if purchase.linked_purchase_token:
            old = await self.entitlements.get_by_purchase_token_hash(hash_token(purchase.linked_purchase_token))
            if old is not None and old.id != ent.id:
                await self.entitlements.move_links(old.id, ent.id)
                old.status = EntitlementStatus.EXPIRED
                await self.session.flush()
        return ent

    async def _apply_tier_changes(self, ent: Entitlement) -> None:
        device_ids = [d.id for d in await self.entitlements.linked_devices(ent.id)]
        await self.ent_service.refresh_tiers(device_ids)
        await self.session.commit()
        if not is_live(ent):
            await self.peer_service.revoke_premium_for_devices(device_ids)

    async def _out(self, ent: Entitlement, device: Device) -> EntitlementOut:
        info = await self.ent_service.resolve(device.id)
        return EntitlementOut(
            id=ent.id,
            store=ent.store,
            product_id=ent.product_id,
            status=ent.status,
            expires_at=ent.expires_at,
            auto_renew=ent.auto_renew,
            linked_devices=await self.entitlements.link_count(ent.id),
            max_devices=ent.plan.max_devices if ent.plan else 1,
            tier=info.tier.value,
        )

    async def _link_and_finish(self, ent: Entitlement, device: Device) -> EntitlementOut:
        if not is_live(ent):
            await self.session.commit()
            raise AppError(
                ErrorCode.INVALID_PURCHASE,
                "This purchase is not active",
                402,
                details={"status": ent.status.value},
            )
        await self.ent_service.link_device(ent, device)
        await self._apply_tier_changes(ent)
        return await self._out(ent, device)

    # ---------------------------------------------------------------- verify
    async def _device(self, device_id: uuid.UUID) -> Device:
        device = await self.devices.get(device_id)
        if device is None:
            raise AppError(ErrorCode.DEVICE_NOT_REGISTERED, "Device not registered", 401)
        return device

    async def verify_google(self, device_id: uuid.UUID, product_id: str, purchase_token: str) -> EntitlementOut:
        """Verify with Google, upsert, link this device and acknowledge."""
        device = await self._device(device_id)
        try:
            purchase = await self.google.get_subscription(purchase_token)
        except StoreVerificationError as exc:
            raise AppError(ErrorCode.INVALID_PURCHASE, "Purchase could not be verified", 400) from exc
        if purchase.product_id != product_id:
            raise AppError(ErrorCode.INVALID_PURCHASE, "Product mismatch", 400)
        ent = await self.upsert(purchase)
        out = await self._link_and_finish(ent, device)
        if purchase.needs_acknowledgement:
            try:
                await self.google.acknowledge(product_id, purchase_token)
            except Exception:
                # Not fatal: the next webhook / verify retries; Google allows 3 days.
                log.warning("google_ack_failed", entitlement_id=str(ent.id))
        return out

    async def verify_apple(self, device_id: uuid.UUID, signed_transaction: str) -> EntitlementOut:
        """Verify a StoreKit 2 JWS, upsert and link this device."""
        device = await self._device(device_id)
        try:
            purchase = await self.apple.verify_transaction(signed_transaction)
        except StoreVerificationError as exc:
            raise AppError(ErrorCode.INVALID_PURCHASE, "Purchase could not be verified", 400) from exc
        ent = await self.upsert(purchase)
        return await self._link_and_finish(ent, device)

    async def unlink(self, caller_id: uuid.UUID, target_id: uuid.UUID) -> None:
        """Free a slot: the caller must share an entitlement with the target device."""
        shared = await self.ent_service.shares_entitlement(caller_id, target_id)
        if not shared:
            raise not_found("Linked device")
        for ent in shared:
            await self.entitlements.unlink(ent.id, target_id)
        await self.session.flush()
        await self.ent_service.refresh_tiers([target_id])
        await self.session.commit()
        await self.peer_service.revoke_premium_for_devices([target_id])

    # -------------------------------------------------------------- webhooks
    async def handle_google_push(self, body: dict[str, Any]) -> str:
        """Process a Pub/Sub push envelope (RTDN). Returns 'processed' or 'duplicate'/'ignored'."""
        message = body.get("message") or {}
        message_id = str(message.get("messageId") or message.get("message_id") or "")
        if not message_id:
            raise AppError(ErrorCode.VALIDATION_ERROR, "Missing messageId", 400)
        if await self.webhooks.exists("google", message_id):
            return "duplicate"
        try:
            data = json.loads(base64.b64decode(message.get("data", "")))
        except (ValueError, binascii.Error) as exc:
            raise AppError(ErrorCode.VALIDATION_ERROR, "Invalid message data", 400) from exc
        if data.get("packageName") != self.settings.google_play_package_name:
            raise AppError(ErrorCode.FORBIDDEN, "Unexpected package", 403)

        event_type = "test"
        ent: Entitlement | None = None
        if sub := data.get("subscriptionNotification"):
            event_type = f"subscription:{sub.get('notificationType')}"
            try:
                purchase = await self.google.get_subscription(sub["purchaseToken"])
            except StoreVerificationError:
                purchase = None
            if purchase is not None:
                ent = await self.upsert(purchase)
        elif voided := data.get("voidedPurchaseNotification"):
            event_type = GOOGLE_VOIDED
            ent = await self.entitlements.get_by_purchase_token_hash(hash_token(voided["purchaseToken"]))
            if ent is not None:
                ent.status = EntitlementStatus.REFUNDED

        if not await self.webhooks.record("google", message_id, event_type):
            await self.session.rollback()
            return "duplicate"
        if ent is not None:
            await self.session.flush()
            await self._apply_tier_changes(ent)
        else:
            await self.session.commit()
        log.info("google_webhook", event_type=event_type, matched=ent is not None)
        return "processed"

    async def handle_apple_notification(self, signed_payload: str) -> str:
        """Process an App Store Server Notification v2."""
        try:
            note = await self.apple.parse_notification(signed_payload)
        except StoreVerificationError as exc:
            raise AppError(ErrorCode.FORBIDDEN, "Invalid notification signature", 403) from exc
        if await self.webhooks.exists("apple", note.event_id):
            return "duplicate"
        ent: Entitlement | None = None
        if note.purchase is not None and note.purchase.original_transaction_id:
            existing = await self.entitlements.get_by_original_transaction_id(note.purchase.original_transaction_id)
            # Only update entitlements we know (a device must verify/restore first to create one).
            if existing is not None:
                ent = await self.upsert(note.purchase)
        if not await self.webhooks.record("apple", note.event_id, note.event_type):
            await self.session.rollback()
            return "duplicate"
        if ent is not None:
            await self.session.flush()
            await self._apply_tier_changes(ent)
        else:
            await self.session.commit()
        log.info("apple_webhook", event_type=note.event_type, matched=ent is not None)
        return "processed"
