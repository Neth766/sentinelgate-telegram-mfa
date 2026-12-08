"""Telegram transports.

``BotApiTransport`` talks to the official Bot API over HTTPS. Errors are
classified so callers can decide whether to retry, mark the chat as blocked or
surface a configuration error. The bot token is placed only in the request URL
and is scrubbed from every exception message.

``DevOutboxTransport`` is a *development-only* transport used when no bot token
is configured: messages go to an in-memory outbox visible on the local
Developer Outbox page. Configuration validation refuses it in production.
"""

from __future__ import annotations

import itertools
import logging
import threading
from collections import deque
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Protocol

import httpx

from app.security.redaction import redact

log = logging.getLogger("sentinelgate.telegram")


class TelegramError(Exception):
    """Classified Telegram failure. ``kind`` drives retry/handling decisions."""

    # kinds: blocked | rate_limited | transient | invalid_request | unauthorized | config
    def __init__(self, kind: str, description: str, *, status: int | None = None,
                 retry_after: float | None = None) -> None:
        super().__init__(f"{kind}: {redact(description)}")
        self.kind = kind
        self.description = redact(description)[:255]
        self.status = status
        self.retry_after = retry_after

    @property
    def retryable(self) -> bool:
        return self.kind in ("rate_limited", "transient")


_BLOCKED_MARKERS = (
    "bot was blocked by the user",
    "user is deactivated",
    "chat not found",
    "bot can't initiate conversation",
    "bot was kicked",
    "have no rights to send",
    "peer_id_invalid",
)


def classify(status: int, description: str, parameters: dict | None) -> TelegramError:
    desc = (description or "").lower()
    if status == 429:
        retry = (parameters or {}).get("retry_after")
        return TelegramError("rate_limited", description, status=status,
                             retry_after=float(retry) if retry is not None else 1.0)
    if status == 401 or (status == 404 and "chat" not in desc):
        return TelegramError("unauthorized", "Bot token rejected by Telegram", status=status)
    if status in (400, 403) and any(m in desc for m in _BLOCKED_MARKERS):
        return TelegramError("blocked", description, status=status)
    if status >= 500:
        return TelegramError("transient", description or "Telegram server error", status=status)
    return TelegramError("invalid_request", description or f"HTTP {status}", status=status)


class TelegramTransport(Protocol):
    name: str

    def call(self, method: str, payload: dict[str, Any] | None = None,
             timeout: float | None = None) -> Any: ...


class BotApiTransport:
    name = "bot_api"

    def __init__(self, token: str, *, api_base: str = "https://api.telegram.org",
                 timeout: float = 8.0, http_client: httpx.Client | None = None) -> None:
        if not token:
            raise ValueError("bot token required")
        self._token = token
        self._base = api_base.rstrip("/")
        self._timeout = timeout
        self._client = http_client or httpx.Client(timeout=timeout)

    def __repr__(self) -> str:  # never leak the token via repr
        return "BotApiTransport(token=<redacted>)"

    def call(self, method: str, payload: dict[str, Any] | None = None,
             timeout: float | None = None) -> Any:
        url = f"{self._base}/bot{self._token}/{method}"
        try:
            resp = self._client.post(url, json=payload or {}, timeout=timeout or self._timeout)
        except httpx.TimeoutException:
            raise TelegramError("transient", f"Timeout calling {method}") from None
        except httpx.HTTPError as exc:
            raise TelegramError("transient", f"Network error calling {method}: {type(exc).__name__}") from None
        try:
            data = resp.json()
        except ValueError:
            raise classify(resp.status_code if resp.status_code >= 400 else 502,
                           f"Non-JSON response from Telegram ({resp.status_code})", None) from None
        if not isinstance(data, dict):
            raise TelegramError("transient", "Malformed response from Telegram")
        if data.get("ok") is True:
            return data.get("result")
        raise classify(int(data.get("error_code") or resp.status_code),
                       str(data.get("description") or ""), data.get("parameters"))


@dataclass
class OutboxMessage:
    id: int
    chat_id: int
    text: str
    reply_markup: dict | None
    created_at: str
    edited: bool = False


@dataclass
class DevOutboxTransport:
    """In-memory transport for local development without a bot token."""

    name: str = "dev_outbox"
    bot_username: str = "sentinelgate_dev_bot"
    messages: deque = field(default_factory=lambda: deque(maxlen=200))
    _ids: itertools.count = field(default_factory=lambda: itertools.count(1))
    _lock: threading.Lock = field(default_factory=threading.Lock)
    fail_next: str | None = None  # dev knob for exercising error UX (e.g. "blocked")

    def call(self, method: str, payload: dict[str, Any] | None = None,
             timeout: float | None = None) -> Any:
        payload = payload or {}
        if self.fail_next:
            kind, self.fail_next = self.fail_next, None
            raise TelegramError(kind, f"Simulated {kind} failure (dev outbox)")
        if method == "getMe":
            return {"id": 1, "is_bot": True, "first_name": "SentinelGate Dev",
                    "username": self.bot_username}
        if method == "sendMessage":
            with self._lock:
                mid = next(self._ids)
                self.messages.appendleft(OutboxMessage(
                    id=mid, chat_id=int(payload["chat_id"]), text=payload.get("text", ""),
                    reply_markup=payload.get("reply_markup"),
                    created_at=datetime.now(UTC).isoformat()))
            return {"message_id": mid, "chat": {"id": payload["chat_id"]}}
        if method == "editMessageText":
            with self._lock:
                for m in self.messages:
                    if m.id == payload.get("message_id"):
                        m.text, m.reply_markup, m.edited = payload.get("text", m.text), payload.get("reply_markup"), True
            return True
        if method in ("answerCallbackQuery", "deleteWebhook", "setWebhook", "setMyCommands"):
            return True
        if method == "getWebhookInfo":
            return {"url": "", "pending_update_count": 0}
        if method == "getUpdates":
            return []
        raise TelegramError("invalid_request", f"Unsupported method in dev outbox: {method}")
