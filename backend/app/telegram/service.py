"""Telegram delivery engine.

Responsibilities: idempotent delivery records, outbound rate limiting (per chat
and global), bounded retries with backoff for transient failures, honouring
``retry_after``, classification of blocked chats, and delivery-failure auditing.
Errors are never swallowed silently: every failure is persisted on the delivery
record, audited and reflected in the API response to the user.
"""

from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app.config import Settings
from app.db import utcnow
from app.models import TelegramDelivery, TelegramIdentity
from app.security.redaction import redact
from app.services.audit import audit
from app.telegram.client import DevOutboxTransport, TelegramError, TelegramTransport

log = logging.getLogger("sentinelgate.telegram")


class _OutboundLimiter:
    """Thread-safe pacing: >= per_chat_interval between messages to one chat, global rate cap."""

    def __init__(self, per_chat_interval: float, global_rate: float, max_wait: float = 3.0) -> None:
        self.per_chat_interval = per_chat_interval
        self.global_interval = 1.0 / global_rate if global_rate > 0 else 0.0
        self.max_wait = max_wait
        self._lock = threading.Lock()
        self._last_chat: dict[int, float] = {}
        self._last_global = 0.0

    def acquire(self, chat_id: int) -> None:
        with self._lock:
            now = time.monotonic()
            ready = max(self._last_chat.get(chat_id, 0.0) + self.per_chat_interval,
                        self._last_global + self.global_interval, now)
            wait = ready - now
            if wait > self.max_wait:
                raise TelegramError("rate_limited", "Local outbound rate limit exceeded",
                                    retry_after=wait)
            self._last_chat[chat_id] = ready
            self._last_global = ready
            if len(self._last_chat) > 10_000:
                self._last_chat.clear()
        if wait > 0:
            time.sleep(wait)


@dataclass
class HealthSnapshot:
    ok: bool
    detail: str
    bot_username: str | None
    checked_at: float


class TelegramService:
    def __init__(self, transport: TelegramTransport, settings: Settings, *,
                 sleep=time.sleep) -> None:
        self.transport = transport
        self.settings = settings
        self._sleep = sleep
        self.limiter = _OutboundLimiter(settings.telegram_per_chat_interval_seconds,
                                        settings.telegram_global_rate_per_second)
        self._health: HealthSnapshot | None = None
        self.bot_username = settings.telegram_bot_username or (
            transport.bot_username if isinstance(transport, DevOutboxTransport) else None)
        # Polling worker status (set by the worker).
        self.poller_status: dict[str, Any] = {"running": False}

    @property
    def mode(self) -> str:
        return self.settings.telegram_mode

    def deep_link(self, token: str) -> str:
        return f"https://t.me/{self.bot_username or 'your_bot'}?start={token}"

    # ---- raw calls ---------------------------------------------------------
    def call(self, method: str, payload: dict | None = None, timeout: float | None = None) -> Any:
        return self.transport.call(method, payload, timeout)

    def best_effort(self, method: str, payload: dict) -> bool:
        try:
            self.transport.call(method, payload)
            return True
        except TelegramError as exc:
            log.warning("telegram %s failed: %s", method, exc)
            return False

    def health(self, force: bool = False) -> HealthSnapshot:
        if self._health and not force and time.time() - self._health.checked_at < 60:
            return self._health
        try:
            me = self.transport.call("getMe", {}, 5.0)
            username = me.get("username") if isinstance(me, dict) else None
            self._health = HealthSnapshot(True, "Bot API reachable", username, time.time())
            if username and not self.bot_username:
                self.bot_username = username
        except TelegramError as exc:
            self._health = HealthSnapshot(False, f"{exc.kind}: {exc.description}", None, time.time())
        return self._health

    # ---- delivery ----------------------------------------------------------
    def send(self, db: DbSession, *, chat_id: int, kind: str, text: str, idempotency_key: str,
             user_id: int | None = None, reply_markup: dict | None = None,
             protect: bool = False) -> TelegramDelivery:
        existing = db.scalar(select(TelegramDelivery).where(
            TelegramDelivery.idempotency_key == idempotency_key))
        if existing is not None and existing.status in ("sent", "pending"):
            return existing  # duplicate-delivery protection
        delivery = existing or TelegramDelivery(
            user_id=user_id, chat_id=chat_id, kind=kind, idempotency_key=idempotency_key)
        delivery.status = "pending"
        if existing is None:
            db.add(delivery)
        db.flush()

        payload: dict[str, Any] = {
            "chat_id": chat_id, "text": text, "parse_mode": "HTML",
            "link_preview_options": {"is_disabled": True},
        }
        if protect:
            payload["protect_content"] = True  # discourages forwarding/saving of OTP messages
        if reply_markup:
            payload["reply_markup"] = reply_markup

        last_error: TelegramError | None = None
        for attempt in range(1, self.settings.telegram_max_send_attempts + 1):
            delivery.attempts = (delivery.attempts or 0) + 1
            try:
                self.limiter.acquire(chat_id)
                result = self.transport.call("sendMessage", payload)
                delivery.status = "sent"
                delivery.sent_at = utcnow()
                delivery.error_class = delivery.error_description = None
                if isinstance(result, dict):
                    delivery.telegram_message_id = result.get("message_id")
                self._mark_identity(db, chat_id, "ok")
                last_error = None
                break
            except TelegramError as exc:
                last_error = exc
                if not exc.retryable or attempt >= self.settings.telegram_max_send_attempts:
                    break
                delay = min(exc.retry_after or 0.4 * (2 ** (attempt - 1)), 3.0)
                self._sleep(delay)

        if last_error is not None:
            delivery.status = "blocked" if last_error.kind == "blocked" else "failed"
            delivery.error_class = last_error.kind
            delivery.error_description = redact(last_error.description)[:255]
            self._mark_identity(db, chat_id, "blocked" if last_error.kind == "blocked" else "failing")
            audit(db, "telegram.delivery_failed",
                  severity="critical" if last_error.kind == "unauthorized" else "warning",
                  outcome="failure", subject_id=user_id,
                  details={"kind": kind, "error_class": last_error.kind,
                           "error": last_error.description, "attempts": delivery.attempts})
            log.warning("telegram delivery failed kind=%s class=%s", kind, last_error.kind)
        db.commit()
        return delivery

    @staticmethod
    def _mark_identity(db: DbSession, chat_id: int, status: str) -> None:
        ident = db.scalar(select(TelegramIdentity).where(TelegramIdentity.chat_id == chat_id))
        if ident is not None:
            ident.delivery_status = status
            ident.last_delivery_at = utcnow()


_service: TelegramService | None = None


def set_telegram_service(svc: TelegramService | None) -> None:
    global _service
    _service = svc


def get_telegram_service() -> TelegramService:
    if _service is None:
        raise RuntimeError("Telegram service not initialised")
    return _service


def build_telegram_service(settings: Settings) -> TelegramService:
    from app.telegram.client import BotApiTransport

    if settings.telegram_mode in ("webhook", "polling"):
        assert settings.telegram_bot_token is not None
        transport: TelegramTransport = BotApiTransport(
            settings.telegram_bot_token.get_secret_value(),
            api_base=settings.telegram_api_base, timeout=settings.telegram_timeout_seconds)
    elif settings.is_dev_outbox:
        transport = DevOutboxTransport(bot_username=settings.telegram_bot_username or "sentinelgate_dev_bot")
    else:
        transport = _DisabledTransport()
    return TelegramService(transport, settings)


class _DisabledTransport:
    name = "disabled"

    def call(self, method: str, payload: dict | None = None, timeout: float | None = None) -> Any:
        raise TelegramError("config", "Telegram integration is disabled (SG_TELEGRAM_MODE=disabled)")
