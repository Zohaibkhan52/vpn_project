"""Play Integrity verdict evaluation and App Attest verification (synthetic chain)."""

import base64
import hashlib
import time
from typing import Any

import cbor2
import httpx
import respx
from cryptography import x509
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec

from app.core.cache import MemoryCache
from app.models.enums import AttestationStatus, Platform
from app.services.attestation_service import (
    APP_ATTEST_NONCE_OID,
    AppAttestVerifier,
    AttestationResult,
    AttestationService,
    PlayIntegrityVerifier,
    evaluate_play_integrity,
    issue_challenge,
    verify_app_attest,
)
from tests.unit.certs import make_cert

PKG = "com.example.vpn"


def _payload(**over: Any) -> dict[str, Any]:
    base = {
        "requestDetails": {"requestPackageName": PKG, "nonce": "chal", "timestampMillis": str(int(time.time() * 1000))},
        "appIntegrity": {"appRecognitionVerdict": "PLAY_RECOGNIZED", "packageName": PKG},
        "deviceIntegrity": {"deviceRecognitionVerdict": ["MEETS_DEVICE_INTEGRITY"]},
    }
    base.update(over)
    return base


def test_play_integrity_verdicts() -> None:
    assert evaluate_play_integrity(_payload(), PKG, "chal").status == AttestationStatus.VERIFIED
    assert evaluate_play_integrity(_payload(), PKG, "other").reason == "nonce_mismatch"
    assert evaluate_play_integrity(_payload(), "com.other", "chal").reason == "package_mismatch"
    bad_app = _payload(appIntegrity={"appRecognitionVerdict": "UNRECOGNIZED_VERSION", "packageName": PKG})
    assert evaluate_play_integrity(bad_app, PKG, "chal").reason == "app_not_recognized"
    rooted = _payload(deviceIntegrity={"deviceRecognitionVerdict": []})
    assert evaluate_play_integrity(rooted, PKG, "chal").reason == "device_integrity"
    stale = _payload(requestDetails={"requestPackageName": PKG, "nonce": "chal", "timestampMillis": "1"})
    assert evaluate_play_integrity(stale, PKG, "chal").reason == "stale_token"


@respx.mock
async def test_play_integrity_verifier_calls_google(settings: Any, monkeypatch: Any) -> None:
    verifier = PlayIntegrityVerifier(settings)

    async def token() -> str:
        return "access"

    monkeypatch.setattr(verifier, "_access_token", token)
    respx.post(f"https://playintegrity.googleapis.com/v1/{PKG}:decodeIntegrityToken").mock(
        return_value=httpx.Response(200, json={"tokenPayloadExternal": _payload()})
    )
    assert (await verifier.verify("tok", "chal", None)).status == AttestationStatus.VERIFIED
    respx.post(f"https://playintegrity.googleapis.com/v1/{PKG}:decodeIntegrityToken").mock(
        return_value=httpx.Response(400)
    )
    assert (await verifier.verify("tok", "chal", None)).reason == "integrity_api_error"


def _app_attest(
    challenge: str, app_id: str, *, counter: int = 0, dev: bool = False
) -> tuple[str, str, x509.Certificate]:
    root_key = ec.generate_private_key(ec.SECP384R1())
    root = make_cert("Attest Root", root_key, "Attest Root", root_key, ca=True)
    leaf_key = ec.generate_private_key(ec.SECP256R1())
    pub = leaf_key.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
    key_id = hashlib.sha256(pub).digest()
    aaguid = b"appattestdevelop" if dev else b"appattest" + b"\x00" * 7
    auth_data = (
        hashlib.sha256(app_id.encode()).digest() + b"\x40" + counter.to_bytes(4, "big") + aaguid
        + len(key_id).to_bytes(2, "big") + key_id + b"\xa0"
    )  # fmt: skip
    nonce = hashlib.sha256(auth_data + hashlib.sha256(challenge.encode()).digest()).digest()
    ext = x509.UnrecognizedExtension(APP_ATTEST_NONCE_OID, b"\x30\x24\xa1\x22\x04\x20" + nonce)
    leaf = make_cert("leaf", leaf_key, "Attest Root", root_key, ca=False, extensions=[ext])
    att = cbor2.dumps(
        {
            "fmt": "apple-appattest",
            "attStmt": {"x5c": [leaf.public_bytes(serialization.Encoding.DER)], "receipt": b""},
            "authData": auth_data,
        }
    )
    return base64.b64encode(att).decode(), base64.b64encode(key_id).decode(), root


def test_app_attest_valid_and_invalid() -> None:
    app_id = "TEAMID.com.example.vpn"
    att, key_id, root = _app_attest("chal", app_id)
    ok = verify_app_attest(
        attestation_b64=att, challenge="chal", key_id_b64=key_id, app_id=app_id, root=root, development=False
    )
    assert ok.status == AttestationStatus.VERIFIED and ok.key_id == key_id

    def check(**kw: Any) -> str | None:
        args = {
            "attestation_b64": att,
            "challenge": "chal",
            "key_id_b64": key_id,
            "app_id": app_id,
            "root": root,
            "development": False,
        }
        args.update(kw)
        return verify_app_attest(**args).reason

    assert check(challenge="other") == "nonce_mismatch"
    assert check(app_id="OTHER.com.example.vpn") == "app_id_mismatch"
    assert check(development=True) == "bad_environment"
    assert check(key_id_b64=base64.b64encode(b"x" * 32).decode()) == "key_id_mismatch"
    _, _, other_root = _app_attest("chal", app_id)
    assert check(root=other_root) == "bad_chain"
    bad_counter, kid2, root2 = _app_attest("chal", app_id, counter=1)
    assert verify_app_attest(attestation_b64=bad_counter, challenge="chal", key_id_b64=kid2, app_id=app_id,
                             root=root2, development=False).reason == "bad_counter"  # fmt: skip


async def test_app_attest_verifier_wrapper(settings: Any) -> None:
    settings.apple_team_id = "TEAMID"
    att, key_id, root = _app_attest("chal", "TEAMID.com.example.vpn")
    verifier = AppAttestVerifier(settings, root_ca_pem=root.public_bytes(serialization.Encoding.PEM))
    assert (await verifier.verify(att, "chal", key_id)).status == AttestationStatus.VERIFIED
    assert (await verifier.verify(att, "chal", None)).reason == "missing_key_id"
    assert (await verifier.verify("!!notbase64", "chal", key_id)).reason == "malformed_attestation"


async def test_service_consumes_challenge_and_dispatches(settings: Any) -> None:
    class Stub:
        async def verify(self, token: str, challenge: str, key_id: str | None) -> AttestationResult:
            return AttestationResult(AttestationStatus.VERIFIED)

    cache = MemoryCache()
    service = AttestationService(cache, settings, {Platform.ANDROID: Stub(), Platform.IOS: Stub()})  # type: ignore[dict-item]
    assert (await service.attest(Platform.ANDROID, None, None, None)).status == AttestationStatus.UNVERIFIED
    challenge = await issue_challenge(cache, 60)
    assert (await service.attest(Platform.ANDROID, "tok", challenge, None)).status == AttestationStatus.VERIFIED
    assert (await service.attest(Platform.ANDROID, "tok", challenge, None)).reason == "invalid_challenge"
    settings.attestation_mode = "off"
    assert (await service.attest(Platform.IOS, "tok", "x", None)).status == AttestationStatus.UNVERIFIED
