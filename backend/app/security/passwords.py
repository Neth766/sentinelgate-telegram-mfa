"""Password hashing (Argon2id) and password policy (NIST SP 800-63B-4 aligned).

Policy: length-based, no composition rules, Unicode allowed (NFKC normalised),
blocklist of commonly-used/compromised and context-specific values.
"""

from __future__ import annotations

import re
import unicodedata
from functools import lru_cache

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

from app.config import get_settings

MIN_LENGTH = 12
MAX_LENGTH = 128

# A compact blocklist of very common passwords. Deployments should extend this
# (e.g. with a k-anonymity breach-corpus check) — see SECURITY_RESEARCH.md.
_COMMON = {
    "password", "password1", "password123", "123456789012", "qwertyuiop", "qwerty123456",
    "iloveyou1234", "letmein12345", "welcome12345", "administrator", "passw0rd1234",
    "changeme1234", "111111111111", "000000000000", "123123123123", "abc123456789",
    "trustno11234", "sentinelgate", "sentinelgate1", "telegram1234", "football1234",
    "monkey123456", "dragon123456", "baseball1234", "superman1234", "qwertyuiop12",
    "1q2w3e4r5t6y", "zaq12wsxcde3", "aaaaaaaaaaaa", "passwordpassword",
}


# Predictable base words that are commonly padded with digits/symbols ("Password1234!").
_COMMON_STEMS = {"password", "passw0rd", "qwerty", "qwertyuiop", "letmein", "welcome", "admin",
                 "administrator", "iloveyou", "sentinelgate", "telegram", "changeme", "abc", ""}


@lru_cache
def _hasher() -> PasswordHasher:
    s = get_settings()
    return PasswordHasher(
        time_cost=s.argon2_time_cost,
        memory_cost=s.argon2_memory_kib,
        parallelism=s.argon2_parallelism,
    )


def normalize(password: str) -> str:
    return unicodedata.normalize("NFKC", password)


def hash_password(password: str) -> str:
    return _hasher().hash(normalize(password))


@lru_cache
def _dummy_hash() -> str:
    return _hasher().hash("dummy-password-for-timing-equalisation")


def verify_password(password_hash: str | None, password: str) -> bool:
    """Verify; when no account exists we still spend the same work (anti-enumeration)."""
    target = password_hash or _dummy_hash()
    try:
        ok = _hasher().verify(target, normalize(password))
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False
    return ok and password_hash is not None


def needs_rehash(password_hash: str) -> bool:
    try:
        return _hasher().check_needs_rehash(password_hash)
    except InvalidHashError:
        return True


def password_problems(password: str, *, username: str = "", email: str = "") -> list[str]:
    problems: list[str] = []
    pw = normalize(password)
    if len(pw) < MIN_LENGTH:
        problems.append(f"Use at least {MIN_LENGTH} characters.")
    if len(pw) > MAX_LENGTH:
        problems.append(f"Use at most {MAX_LENGTH} characters.")
    lowered = pw.lower()
    stem = re.sub(r"[\d\W_]+$", "", lowered)
    if lowered in _COMMON or stem in _COMMON_STEMS or len(set(lowered)) <= 2:
        problems.append("This password is too common or predictable.")
    for ctx in (username.lower(), email.lower().split("@")[0]):
        if ctx and len(ctx) >= 4 and ctx in lowered:
            problems.append("Do not include your username or email in the password.")
            break
    return problems
