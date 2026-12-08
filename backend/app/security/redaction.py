"""Log redaction: secrets must never reach log sinks.

Applied as a logging.Filter on the root logger. Also used to sanitise audit
details and Telegram error descriptions before persisting them.
"""

from __future__ import annotations

import logging
import re
from typing import Any

# Telegram bot tokens look like 123456789:AA...(35 chars)
_BOT_TOKEN_RE = re.compile(r"\b\d{5,12}:[A-Za-z0-9_-]{30,}\b")
_BOT_URL_RE = re.compile(r"/bot[^/\s]+/")
_KV_RE = re.compile(
    r"(?i)\b(otp|code|password|passwd|secret|token|recovery_code|authorization|cookie)"
    r"(\"?\s*[:=]\s*\"?)([^\s\",&}]+)"
)

SENSITIVE_KEYS = {
    "otp", "code", "password", "new_password", "current_password", "token", "secret",
    "recovery_code", "recovery_codes", "bot_token", "authorization", "cookie", "session",
    "csrf", "link_token", "confirm_code",
}


def redact(text: str) -> str:
    if not text:
        return text
    text = _BOT_URL_RE.sub("/bot<redacted>/", text)
    text = _BOT_TOKEN_RE.sub("<redacted-bot-token>", text)
    text = _KV_RE.sub(lambda m: f"{m.group(1)}{m.group(2)}<redacted>", text)
    return text


def sanitize_details(details: dict[str, Any] | None, max_len: int = 300) -> dict[str, Any]:
    clean: dict[str, Any] = {}
    for k, v in (details or {}).items():
        if k.lower() in SENSITIVE_KEYS:
            clean[k] = "<redacted>"
        elif isinstance(v, str):
            clean[k] = redact(v)[:max_len]
        elif isinstance(v, (int, float, bool)) or v is None:
            clean[k] = v
        elif isinstance(v, (list, tuple)):
            clean[k] = [redact(str(i))[:max_len] for i in list(v)[:20]]
        elif isinstance(v, dict):
            clean[k] = sanitize_details(v, max_len)
        else:
            clean[k] = redact(str(v))[:max_len]
    return clean


class RedactingFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        try:
            msg = record.getMessage()
        except Exception:  # pragma: no cover
            return True
        red = redact(msg)
        if red != msg:
            record.msg = red
            record.args = ()
        return True


def install_log_redaction() -> None:
    root = logging.getLogger()
    if not any(isinstance(f, RedactingFilter) for f in root.filters):
        root.addFilter(RedactingFilter())
    for handler in root.handlers:
        if not any(isinstance(f, RedactingFilter) for f in handler.filters):
            handler.addFilter(RedactingFilter())
    # httpx logs full request URLs (which contain the bot token) at INFO.
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)
