"""App Store: StoreKit 2 JWS verification, App Store Server API, Server Notifications v2."""

from __future__ import annotations

import base64
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
import jwt
import structlog
from cryptography import x509
from cryptography.hazmat.primitives import hashes
from cryptography.x509.oid import ObjectIdentifier

from app.core.config import Settings, get_settings
from app.models.enums import EntitlementStatus, Store
from app.services.store_billing.base import StoreNotification, StorePurchase, StoreVerificationError

log = structlog.get_logger(__name__)
LEAF_OID = ObjectIdentifier("1.2.840.113635.100.6.11.1")
INTERMEDIATE_OID = ObjectIdentifier("1.2.840.113635.100.6.2.1")
API_PRODUCTION = "https://api.storekit.itunes.apple.com"
API_SANDBOX = "https://api.storekit-sandbox.itunes.apple.com"

_STATUS_MAP = {
    1: EntitlementStatus.ACTIVE,
    2: EntitlementStatus.EXPIRED,
    3: EntitlementStatus.EXPIRED,  # billing retry without grace period
    4: EntitlementStatus.GRACE,
    5: EntitlementStatus.REVOKED,
}


def _ms(value: Any) -> datetime | None:
    return datetime.fromtimestamp(int(value) / 1000, tz=UTC) if value else None


def verify_apple_jws(token: str, root: x509.Certificate) -> dict[str, Any]:
    """Verify an Apple-signed JWS: x5c chain to the pinned root, Apple OIDs, ES256 signature."""
    try:
        header = jwt.get_unverified_header(token)
        chain = [x509.load_der_x509_certificate(base64.b64decode(c)) for c in header.get("x5c", [])]
    except Exception as exc:
        raise StoreVerificationError("malformed JWS") from exc
    if header.get("alg") != "ES256" or len(chain) != 3:
        raise StoreVerificationError("unexpected JWS header")
    leaf, intermediate, presented_root = chain
    if presented_root.fingerprint(hashes.SHA256()) != root.fingerprint(hashes.SHA256()):
        raise StoreVerificationError("untrusted root")
    try:
        leaf.verify_directly_issued_by(intermediate)
        intermediate.verify_directly_issued_by(root)
        leaf.extensions.get_extension_for_oid(LEAF_OID)
        intermediate.extensions.get_extension_for_oid(INTERMEDIATE_OID)
    except Exception as exc:
        raise StoreVerificationError("invalid certificate chain") from exc
    unverified = jwt.decode(token, options={"verify_signature": False})
    effective = _ms(unverified.get("signedDate")) or datetime.now(UTC)
    for cert in (leaf, intermediate, root):
        if not cert.not_valid_before_utc <= effective <= cert.not_valid_after_utc:
            raise StoreVerificationError("certificate not valid at signing time")
    try:
        return dict(jwt.decode(token, key=leaf.public_key(), algorithms=["ES256"], options={"verify_aud": False}))  # type: ignore[arg-type]
    except jwt.PyJWTError as exc:
        raise StoreVerificationError("bad JWS signature") from exc


def map_transaction(
    tx: dict[str, Any], status_code: int | None = None, renewal: dict[str, Any] | None = None
) -> StorePurchase:
    """Convert a JWSTransactionDecodedPayload (+ optional status / renewal info) to a StorePurchase."""
    expires = _ms(tx.get("expiresDate"))
    if tx.get("revocationDate"):
        status = EntitlementStatus.REFUNDED if tx.get("revocationReason") in (0, 1) else EntitlementStatus.REVOKED
    elif status_code is not None:
        status = _STATUS_MAP.get(status_code, EntitlementStatus.EXPIRED)
    else:
        status = EntitlementStatus.ACTIVE if expires and expires > datetime.now(UTC) else EntitlementStatus.EXPIRED
    if renewal and status == EntitlementStatus.GRACE and renewal.get("gracePeriodExpiresDate"):
        expires = max(filter(None, [expires, _ms(renewal["gracePeriodExpiresDate"])]))
    auto_renew = bool(renewal.get("autoRenewStatus", 0)) if renewal else status == EntitlementStatus.ACTIVE
    return StorePurchase(
        store=Store.APP_STORE,
        product_id=str(tx.get("productId", "")),
        status=status,
        expires_at=expires,
        auto_renew=auto_renew,
        original_transaction_id=str(tx["originalTransactionId"]),
    )


class AppStoreClient:
    """Real App Store client."""

    def __init__(
        self,
        settings: Settings | None = None,
        root_pem: bytes | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.settings = settings or get_settings()
        self._root_pem = root_pem
        self._transport = transport

    def _root(self) -> x509.Certificate:
        pem = self._root_pem or Path(self.settings.apple_root_ca_path).read_bytes()
        try:
            return x509.load_pem_x509_certificate(pem)
        except ValueError:
            return x509.load_der_x509_certificate(pem)

    def _check_app(self, payload: dict[str, Any]) -> None:
        if payload.get("bundleId") != self.settings.apple_bundle_id:
            raise StoreVerificationError("bundle id mismatch")

    def _api_configured(self) -> bool:
        s = self.settings
        return bool(s.apple_issuer_id and s.apple_key_id and s.apple_private_key_path)

    def _api_token(self) -> str:
        s = self.settings
        now = int(time.time())
        key = Path(s.apple_private_key_path).read_text()
        return jwt.encode(
            {
                "iss": s.apple_issuer_id,
                "iat": now,
                "exp": now + 1200,
                "aud": "appstoreconnect-v1",
                "bid": s.apple_bundle_id,
            },
            key,
            algorithm="ES256",
            headers={"kid": s.apple_key_id, "typ": "JWT"},
        )

    async def _status(
        self, original_tx: str, environment: str
    ) -> tuple[int, dict[str, Any], dict[str, Any] | None] | None:
        base = API_SANDBOX if environment == "Sandbox" else API_PRODUCTION
        async with httpx.AsyncClient(timeout=10, transport=self._transport) as client:
            resp = await client.get(
                f"{base}/inApps/v1/subscriptions/{original_tx}",
                headers={"Authorization": f"Bearer {self._api_token()}"},
            )
        if resp.status_code == 404:
            return None
        resp.raise_for_status()
        root = self._root()
        for group in resp.json().get("data", []):
            for last in group.get("lastTransactions", []):
                if str(last.get("originalTransactionId")) != original_tx:
                    continue
                tx = verify_apple_jws(last["signedTransactionInfo"], root)
                renewal = verify_apple_jws(last["signedRenewalInfo"], root) if last.get("signedRenewalInfo") else None
                return int(last["status"]), tx, renewal
        return None

    async def verify_transaction(self, signed_transaction: str) -> StorePurchase:
        """Verify a StoreKit 2 transaction; refresh from the App Store Server API when configured."""
        tx = verify_apple_jws(signed_transaction, self._root())
        self._check_app(tx)
        if tx.get("type") != "Auto-Renewable Subscription":
            raise StoreVerificationError("not a subscription")
        if self._api_configured():
            try:
                status = await self._status(str(tx["originalTransactionId"]), str(tx.get("environment", "")))
            except httpx.HTTPError as exc:
                log.warning("apple_status_api_error", error=type(exc).__name__)
                status = None
            if status is not None:
                code, latest, renewal = status
                self._check_app(latest)
                return map_transaction(latest, code, renewal)
        return map_transaction(tx)

    async def parse_notification(self, signed_payload: str) -> StoreNotification:
        """Verify an App Store Server Notification v2 and extract the transaction state."""
        root = self._root()
        payload = verify_apple_jws(signed_payload, root)
        data = payload.get("data", {})
        if data.get("bundleId") and data["bundleId"] != self.settings.apple_bundle_id:
            raise StoreVerificationError("bundle id mismatch")
        purchase = None
        if data.get("signedTransactionInfo"):
            tx = verify_apple_jws(data["signedTransactionInfo"], root)
            renewal = verify_apple_jws(data["signedRenewalInfo"], root) if data.get("signedRenewalInfo") else None
            code = data.get("status")
            purchase = map_transaction(tx, int(code) if code is not None else None, renewal)
            ntype = payload.get("notificationType", "")
            if ntype == "REFUND":
                purchase.status = EntitlementStatus.REFUNDED
            elif ntype == "REVOKE":
                purchase.status = EntitlementStatus.REVOKED
        event_type = payload.get("notificationType", "UNKNOWN")
        if payload.get("subtype"):
            event_type += f":{payload['subtype']}"
        return StoreNotification(event_id=str(payload["notificationUUID"]), event_type=event_type, purchase=purchase)
