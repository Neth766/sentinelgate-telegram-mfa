"""CSRF protection: signed double-submit token + Origin verification.

- ``GET /api/auth/csrf`` issues ``nonce.signature`` in a readable cookie.
- Every unsafe request must echo it in ``X-CSRF-Token``; the header must equal
  the cookie *and* carry a valid HMAC signature (prevents cookie-tossing with
  forged values). The custom header also forces a CORS preflight cross-origin.
- When an ``Origin`` header is present it must be an allowed origin.
- Session cookies are additionally ``SameSite=Lax``.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
from urllib.parse import urlsplit

from app.config import get_settings

UNSAFE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}
EXEMPT_PATHS = {"/api/telegram/webhook"}  # authenticated by Telegram's secret token instead
HEADER = "x-csrf-token"


def _sig(nonce: str) -> str:
    return hmac.new(get_settings().derive_key("csrf"), nonce.encode(), hashlib.sha256).hexdigest()[:32]


def new_token() -> str:
    nonce = secrets.token_urlsafe(18)
    return f"{nonce}.{_sig(nonce)}"


def valid_token(token: str | None) -> bool:
    if not token or "." not in token or len(token) > 128:
        return False
    nonce, sig = token.rsplit(".", 1)
    return hmac.compare_digest(_sig(nonce), sig)


def origin_allowed(origin: str | None) -> bool:
    if origin is None:
        return True
    s = get_settings()
    allowed = {o.rstrip("/") for o in s.allowed_origins}
    pu = urlsplit(s.public_url)
    allowed.add(f"{pu.scheme}://{pu.netloc}")
    return origin.rstrip("/") in allowed


def check(method: str, path: str, origin: str | None, cookie: str | None, header: str | None) -> str | None:
    """Return an error code, or None when the request passes."""
    if method not in UNSAFE_METHODS or not path.startswith("/api/") or path in EXEMPT_PATHS:
        return None
    if not origin_allowed(origin):
        return "origin_not_allowed"
    if not cookie or not header or not hmac.compare_digest(cookie, header) or not valid_token(header):
        return "csrf_failed"
    return None
