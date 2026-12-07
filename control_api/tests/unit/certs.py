"""Helpers that build synthetic Apple-like certificate chains for verifier tests."""

import base64
from datetime import UTC, datetime, timedelta

import jwt
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID

from app.services.store_billing.apple import INTERMEDIATE_OID, LEAF_OID


def _name(cn: str) -> x509.Name:
    return x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, cn)])


def make_cert(
    cn: str,
    key: ec.EllipticCurvePrivateKey,
    issuer_cn: str,
    issuer_key: ec.EllipticCurvePrivateKey,
    *,
    ca: bool,
    extensions: list[x509.ExtensionType] | None = None,
    days: int = 365,
) -> x509.Certificate:
    """Build a certificate signed by `issuer_key`."""
    now = datetime.now(UTC)
    builder = (
        x509.CertificateBuilder()
        .subject_name(_name(cn))
        .issuer_name(_name(issuer_cn))
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(days=1))
        .not_valid_after(now + timedelta(days=days))
        .add_extension(x509.BasicConstraints(ca=ca, path_length=None), critical=True)
    )
    for ext in extensions or []:
        builder = builder.add_extension(ext, critical=False)
    return builder.sign(issuer_key, hashes.SHA256())


class AppleChain:
    """root → intermediate → leaf with Apple's marker OIDs; can sign JWS like the App Store."""

    def __init__(self) -> None:
        self.root_key = ec.generate_private_key(ec.SECP256R1())
        self.inter_key = ec.generate_private_key(ec.SECP256R1())
        self.leaf_key = ec.generate_private_key(ec.SECP256R1())
        self.root = make_cert("Test Root", self.root_key, "Test Root", self.root_key, ca=True)
        self.inter = make_cert(
            "Test WWDR", self.inter_key, "Test Root", self.root_key, ca=True,
            extensions=[x509.UnrecognizedExtension(INTERMEDIATE_OID, b"\x05\x00")],
        )  # fmt: skip
        self.leaf = make_cert(
            "Test StoreKit", self.leaf_key, "Test WWDR", self.inter_key, ca=False,
            extensions=[x509.UnrecognizedExtension(LEAF_OID, b"\x05\x00")],
        )  # fmt: skip

    @property
    def root_pem(self) -> bytes:
        return self.root.public_bytes(serialization.Encoding.PEM)

    def sign(self, payload: dict, signer: ec.EllipticCurvePrivateKey | None = None) -> str:  # type: ignore[type-arg]
        x5c = [
            base64.b64encode(c.public_bytes(serialization.Encoding.DER)).decode()
            for c in (self.leaf, self.inter, self.root)
        ]
        return jwt.encode(payload, signer or self.leaf_key, algorithm="ES256", headers={"x5c": x5c})
