"""Cryptographic helpers: device tokens, IP hashing, Fernet, Argon2id, admin JWT, WireGuard keys."""

from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import secrets
import uuid
from datetime import UTC, date, datetime, timedelta
from functools import lru_cache
from typing import Any

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey

from app.core.config import get_settings

JWT_ALGORITHM = "HS256"
_password_hasher = PasswordHasher()  # argon2id with library defaults (RFC 9106 low-memory profile)


# ---------------------------------------------------------------------------
# Opaque tokens
# ---------------------------------------------------------------------------
def generate_token() -> str:
    """Return a new 256-bit URL-safe random token."""
    return secrets.token_urlsafe(32)


def hash_token(token: str) -> str:
    """Return the SHA-256 hex digest of a token. Only this value is ever stored."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def constant_time_equals(a: str, b: str) -> bool:
    """Compare two strings in constant time."""
    return hmac.compare_digest(a.encode("utf-8"), b.encode("utf-8"))


def hash_ip(ip: str, day: date | None = None) -> str:
    """Hash a client IP with a salt that rotates daily, so raw IPs are never stored."""
    day = day or datetime.now(UTC).date()
    secret = get_settings().ip_hash_secret.encode("utf-8")
    salt = hmac.new(secret, day.isoformat().encode(), hashlib.sha256).digest()
    return hmac.new(salt, ip.encode("utf-8"), hashlib.sha256).hexdigest()


# ---------------------------------------------------------------------------
# Fernet (secrets at rest)
# ---------------------------------------------------------------------------
@lru_cache
def _fernet(key: str) -> Fernet:
    return Fernet(key.encode())


def encrypt_secret(value: str) -> str:
    """Encrypt a secret with the configured Fernet key."""
    return _fernet(get_settings().fernet_key).encrypt(value.encode()).decode()


def decrypt_secret(value: str) -> str:
    """Decrypt a Fernet-encrypted secret. Raises ValueError if tampered or wrong key."""
    try:
        return _fernet(get_settings().fernet_key).decrypt(value.encode()).decode()
    except InvalidToken as exc:
        raise ValueError("Unable to decrypt secret") from exc


# ---------------------------------------------------------------------------
# Passwords (Argon2id)
# ---------------------------------------------------------------------------
def hash_password(password: str) -> str:
    """Hash a password with Argon2id."""
    return _password_hasher.hash(password)


def verify_password(password_hash: str, password: str) -> bool:
    """Verify a password against an Argon2id hash."""
    try:
        return _password_hasher.verify(password_hash, password)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


_DUMMY_HASH = _password_hasher.hash("dummy-password-for-timing")


def burn_password_check(password: str) -> None:
    """Run a password verification against a dummy hash to equalise timing for unknown emails."""
    verify_password(_DUMMY_HASH, password)


# ---------------------------------------------------------------------------
# Admin JWT
# ---------------------------------------------------------------------------
def create_admin_jwt(admin_id: uuid.UUID, token_type: str, ttl: timedelta) -> str:
    """Create a signed admin JWT (`access` or `mfa`)."""
    now = datetime.now(UTC)
    payload: dict[str, Any] = {
        "sub": str(admin_id),
        "typ": token_type,
        "iat": int(now.timestamp()),
        "exp": int((now + ttl).timestamp()),
        "jti": secrets.token_hex(8),
    }
    return jwt.encode(payload, get_settings().admin_jwt_secret, algorithm=JWT_ALGORITHM)


def decode_admin_jwt(token: str, expected_type: str) -> uuid.UUID:
    """Decode and validate an admin JWT; returns the admin id. Raises ValueError on any failure."""
    try:
        payload = jwt.decode(
            token,
            get_settings().admin_jwt_secret,
            algorithms=[JWT_ALGORITHM],
            options={"require": ["exp", "sub", "typ"]},
        )
    except jwt.PyJWTError as exc:
        raise ValueError("invalid token") from exc
    if payload.get("typ") != expected_type:
        raise ValueError("wrong token type")
    try:
        return uuid.UUID(payload["sub"])
    except (ValueError, TypeError) as exc:
        raise ValueError("invalid subject") from exc


# ---------------------------------------------------------------------------
# WireGuard keys
# ---------------------------------------------------------------------------
def is_valid_wg_key(key: str) -> bool:
    """Return True if `key` is standard base64 of exactly 32 bytes."""
    if not isinstance(key, str) or len(key) != 44 or not key.endswith("="):
        return False
    try:
        return len(base64.b64decode(key, validate=True)) == 32
    except (binascii.Error, ValueError):
        return False


def generate_wg_keypair() -> tuple[str, str]:
    """Generate an X25519 keypair; returns (private_b64, public_b64) in WireGuard format."""
    private = X25519PrivateKey.generate()
    priv_raw = private.private_bytes(
        serialization.Encoding.Raw, serialization.PrivateFormat.Raw, serialization.NoEncryption()
    )
    pub_raw = private.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    return base64.b64encode(priv_raw).decode(), base64.b64encode(pub_raw).decode()
