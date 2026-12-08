"""Cryptographic primitives.

- All randomness comes from :mod:`secrets` (OS CSPRNG).
- High-entropy bearer values (session tokens, link tokens, pending-login binding
  values) are stored as HMAC-SHA256 under a purpose-specific derived key.
- Low-entropy values (OTPs, link confirmation codes) are MACed together with the
  identifier of the challenge they belong to, so a code is only meaningful for
  its own challenge/transaction and a database dump alone cannot verify guesses
  without the server key.
"""

from __future__ import annotations

import hashlib
import hmac
import re
import secrets

from app.config import get_settings

# Crockford-style alphabet without ambiguous characters (no I, L, O, U, 0, 1).
_RECOVERY_ALPHABET = "23456789ABCDEFGHJKMNPQRSTVWXYZ"
_TOKEN_RE = re.compile(r"^[A-Za-z0-9_-]{20,64}$")


def random_token(nbytes: int = 32) -> str:
    """URL-safe token; 32 bytes -> 43 chars (fits Telegram's 64-char start parameter)."""
    return secrets.token_urlsafe(nbytes)


def looks_like_token(value: str) -> bool:
    return bool(_TOKEN_RE.fullmatch(value or ""))


def _mac(purpose: str, message: str) -> str:
    key = get_settings().derive_key(purpose)
    return hmac.new(key, message.encode("utf-8"), hashlib.sha256).hexdigest()


def hash_token(token: str, purpose: str = "token") -> str:
    return _mac(f"token:{purpose}", token)


def generate_numeric_code(digits: int) -> str:
    return f"{secrets.randbelow(10**digits):0{digits}d}"


def mac_code(purpose: str, binding_id: str, code: str) -> str:
    """MAC a short code bound to the identifier of its challenge."""
    return _mac(f"code:{purpose}", f"{binding_id}:{code}")


def verify_code(purpose: str, binding_id: str, code: str, expected_hash: str) -> bool:
    candidate = mac_code(purpose, binding_id, code)
    return hmac.compare_digest(candidate, expected_hash)


def generate_recovery_code() -> str:
    raw = "".join(secrets.choice(_RECOVERY_ALPHABET) for _ in range(10))  # ~49 bits
    return f"{raw[:5]}-{raw[5:]}"


def normalize_recovery_code(code: str) -> str:
    return re.sub(r"[\s-]", "", (code or "")).upper()


def hash_recovery_code(user_public_id: str, code: str) -> str:
    return _mac("recovery", f"{user_public_id}:{normalize_recovery_code(code)}")


def constant_time_equals(a: str, b: str) -> bool:
    return hmac.compare_digest(a.encode(), b.encode())


def identifier_key(identifier: str) -> str:
    """Pseudonymous key for a login identifier (used for throttling, never reversible)."""
    return _mac("identifier", identifier.strip().lower())[:40]
