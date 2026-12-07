"""App attestation: Google Play Integrity and Apple App Attest, behind a mockable interface.

Flow: the app gets a one-time nonce from `POST /devices/challenge`, binds it into the attestation
(Play Integrity `nonce` / App Attest `clientDataHash = SHA256(challenge)`), and sends the token at
registration. The policy (`ATTESTATION_MODE`) decides whether failures block registration.
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import secrets
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

import cbor2
import httpx
import structlog
from cryptography import x509
from cryptography.hazmat.primitives import serialization
from cryptography.x509.oid import ObjectIdentifier

from app.core.cache import Cache
from app.core.config import Settings, get_settings
from app.models.enums import AttestationStatus, Platform

log = structlog.get_logger(__name__)

CHALLENGE_PREFIX = "attest:challenge:"
APP_ATTEST_NONCE_OID = ObjectIdentifier("1.2.840.113635.100.8.2")
PLAY_INTEGRITY_SCOPE = "https://www.googleapis.com/auth/playintegrity"


@dataclass(slots=True)
class AttestationResult:
    """Outcome of verifying an attestation token."""

    status: AttestationStatus
    reason: str | None = None
    key_id: str | None = None


class AttestationVerifier(Protocol):
    """Verifies an attestation token bound to `challenge`."""

    async def verify(self, token: str, challenge: str, key_id: str | None) -> AttestationResult: ...


# ---------------------------------------------------------------------------
# Challenges
# ---------------------------------------------------------------------------
async def issue_challenge(cache: Cache, ttl: int) -> str:
    """Create a single-use challenge stored in the cache."""
    challenge = secrets.token_urlsafe(32)
    await cache.set_if_absent(CHALLENGE_PREFIX + challenge, "1", ttl)
    return challenge


async def consume_challenge(cache: Cache, challenge: str | None) -> bool:
    """Atomically consume a challenge; returns True if it existed."""
    if not challenge:
        return False
    return (await cache.pop(CHALLENGE_PREFIX + challenge)) is not None


# ---------------------------------------------------------------------------
# Google Play Integrity
# ---------------------------------------------------------------------------
class PlayIntegrityVerifier:
    """Decodes a Play Integrity token through Google's server API and checks the verdicts."""

    def __init__(self, settings: Settings, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self.settings = settings
        self._transport = transport

    async def _access_token(self) -> str:
        from google.auth.transport.requests import Request
        from google.oauth2 import service_account

        def _refresh() -> str:
            creds = service_account.Credentials.from_service_account_file(  # type: ignore[no-untyped-call]
                self.settings.google_service_account_json_path, scopes=[PLAY_INTEGRITY_SCOPE]
            )
            creds.refresh(Request())
            return str(creds.token)

        return await asyncio.to_thread(_refresh)

    async def verify(self, token: str, challenge: str, key_id: str | None) -> AttestationResult:
        pkg = self.settings.google_play_package_name
        url = f"https://playintegrity.googleapis.com/v1/{pkg}:decodeIntegrityToken"
        try:
            access = await self._access_token()
            async with httpx.AsyncClient(timeout=10, transport=self._transport) as client:
                resp = await client.post(
                    url, json={"integrity_token": token}, headers={"Authorization": f"Bearer {access}"}
                )
            resp.raise_for_status()
            payload = resp.json()["tokenPayloadExternal"]
        except Exception as exc:
            log.warning("play_integrity_error", error=type(exc).__name__)
            return AttestationResult(AttestationStatus.FAILED, "integrity_api_error")
        return evaluate_play_integrity(payload, pkg, challenge)


def evaluate_play_integrity(payload: dict[str, Any], package: str, challenge: str) -> AttestationResult:
    """Check a decoded Play Integrity payload against our package, nonce and verdict policy."""
    req = payload.get("requestDetails", {})
    if req.get("requestPackageName") != package:
        return AttestationResult(AttestationStatus.FAILED, "package_mismatch")
    if req.get("nonce") != challenge:
        return AttestationResult(AttestationStatus.FAILED, "nonce_mismatch")
    ts_ms = int(req.get("timestampMillis", 0))
    if abs(time.time() * 1000 - ts_ms) > 10 * 60 * 1000:
        return AttestationResult(AttestationStatus.FAILED, "stale_token")
    app = payload.get("appIntegrity", {})
    if app.get("appRecognitionVerdict") != "PLAY_RECOGNIZED" or app.get("packageName") != package:
        return AttestationResult(AttestationStatus.FAILED, "app_not_recognized")
    verdicts = payload.get("deviceIntegrity", {}).get("deviceRecognitionVerdict", [])
    if "MEETS_DEVICE_INTEGRITY" not in verdicts and "MEETS_STRONG_INTEGRITY" not in verdicts:
        return AttestationResult(AttestationStatus.FAILED, "device_integrity")
    return AttestationResult(AttestationStatus.VERIFIED)


# ---------------------------------------------------------------------------
# Apple App Attest
# ---------------------------------------------------------------------------
class AppAttestVerifier:
    """Verifies an App Attest attestation object (Apple's documented server-side steps 1-9)."""

    def __init__(self, settings: Settings, root_ca_pem: bytes | None = None) -> None:
        self.settings = settings
        self._root_pem = root_ca_pem

    def _root(self) -> x509.Certificate:
        pem = self._root_pem or Path(self.settings.apple_app_attest_root_ca_path).read_bytes()
        return x509.load_pem_x509_certificate(pem)

    async def verify(self, token: str, challenge: str, key_id: str | None) -> AttestationResult:
        if not key_id:
            return AttestationResult(AttestationStatus.FAILED, "missing_key_id")
        try:
            return verify_app_attest(
                attestation_b64=token,
                challenge=challenge,
                key_id_b64=key_id,
                app_id=f"{self.settings.apple_team_id}.{self.settings.apple_bundle_id}",
                root=self._root(),
                development=self.settings.apple_app_attest_environment == "development",
            )
        except Exception as exc:
            log.warning("app_attest_error", error=type(exc).__name__)
            return AttestationResult(AttestationStatus.FAILED, "malformed_attestation")


def verify_app_attest(
    *,
    attestation_b64: str,
    challenge: str,
    key_id_b64: str,
    app_id: str,
    root: x509.Certificate,
    development: bool,
) -> AttestationResult:
    """Verify an App Attest attestation object. Pure function (testable with a synthetic chain)."""
    att = cbor2.loads(base64.b64decode(attestation_b64))
    if att.get("fmt") != "apple-appattest":
        return AttestationResult(AttestationStatus.FAILED, "bad_format")
    x5c = att["attStmt"]["x5c"]
    certs = [x509.load_der_x509_certificate(c) for c in x5c]
    leaf, intermediates = certs[0], certs[1:]
    # 1. chain: leaf -> intermediate(s) -> pinned Apple App Attestation root
    chain = [leaf, *intermediates]
    try:
        for child, parent in zip(chain, [*intermediates, root], strict=True):
            child.verify_directly_issued_by(parent)
    except Exception:
        return AttestationResult(AttestationStatus.FAILED, "bad_chain")
    now = time.time()
    for cert in [*chain, root]:
        if not (cert.not_valid_before_utc.timestamp() <= now <= cert.not_valid_after_utc.timestamp()):
            return AttestationResult(AttestationStatus.FAILED, "cert_expired")
    auth_data: bytes = att["authData"]
    # 2-4. nonce = SHA256(authData || SHA256(challenge)) must equal the leaf extension value
    client_data_hash = hashlib.sha256(challenge.encode()).digest()
    nonce = hashlib.sha256(auth_data + client_data_hash).digest()
    ext = leaf.extensions.get_extension_for_oid(APP_ATTEST_NONCE_OID).value
    ext_der: bytes = ext.value  # type: ignore[attr-defined]
    if not ext_der.endswith(nonce):
        return AttestationResult(AttestationStatus.FAILED, "nonce_mismatch")
    # 5. key id = SHA256(public key X9.62 uncompressed point)
    pub = leaf.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
    if hashlib.sha256(pub).digest() != base64.b64decode(key_id_b64):
        return AttestationResult(AttestationStatus.FAILED, "key_id_mismatch")
    # 6. rpIdHash, 7. counter == 0, 8. aaguid, 9. credentialId == key id
    rp_id_hash, counter = auth_data[:32], int.from_bytes(auth_data[33:37], "big")
    if rp_id_hash != hashlib.sha256(app_id.encode()).digest():
        return AttestationResult(AttestationStatus.FAILED, "app_id_mismatch")
    if counter != 0:
        return AttestationResult(AttestationStatus.FAILED, "bad_counter")
    aaguid = auth_data[37:53]
    expected = b"appattestdevelop" if development else b"appattest" + b"\x00" * 7
    if aaguid != expected:
        return AttestationResult(AttestationStatus.FAILED, "bad_environment")
    cred_len = int.from_bytes(auth_data[53:55], "big")
    if auth_data[55 : 55 + cred_len] != base64.b64decode(key_id_b64):
        return AttestationResult(AttestationStatus.FAILED, "credential_mismatch")
    return AttestationResult(AttestationStatus.VERIFIED, key_id=key_id_b64)


# ---------------------------------------------------------------------------
# Service
# ---------------------------------------------------------------------------
class AttestationService:
    """Chooses the verifier for the platform and applies challenge handling."""

    def __init__(
        self,
        cache: Cache,
        settings: Settings | None = None,
        verifiers: dict[Platform, AttestationVerifier] | None = None,
    ) -> None:
        self.cache = cache
        self.settings = settings or get_settings()
        self.verifiers = verifiers or {
            Platform.ANDROID: PlayIntegrityVerifier(self.settings),
            Platform.IOS: AppAttestVerifier(self.settings),
        }

    async def attest(
        self, platform: Platform, token: str | None, challenge: str | None, key_id: str | None
    ) -> AttestationResult:
        """Verify an attestation; returns UNVERIFIED when no token is supplied or mode is off."""
        if self.settings.attestation_mode == "off" or not token:
            return AttestationResult(AttestationStatus.UNVERIFIED, "not_provided")
        if not await consume_challenge(self.cache, challenge):
            return AttestationResult(AttestationStatus.FAILED, "invalid_challenge")
        assert challenge is not None
        result = await self.verifiers[platform].verify(token, challenge, key_id)
        log.info("attestation", platform=platform.value, status=result.status.value, reason=result.reason)
        return result
