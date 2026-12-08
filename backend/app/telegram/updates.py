"""Telegram update validation, idempotency and dispatch.

Shared by the webhook endpoint, the long-polling worker and the dev simulator,
so every path enforces identical validation and duplicate protection.
"""

from __future__ import annotations

import logging
import re

from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session as DbSession

from app.config import get_settings
from app.models import ProcessedUpdate, TelegramIdentity
from app.services import challenges, linking
from app.telegram import templates
from app.telegram.service import TelegramService

log = logging.getLogger("sentinelgate.telegram.updates")


class TgUser(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: int = Field(gt=0, lt=2**52)
    is_bot: bool = False
    first_name: str = Field(default="", max_length=256)
    last_name: str | None = Field(default=None, max_length=256)
    username: str | None = Field(default=None, max_length=64)


class TgChat(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: int
    type: str


class TgMessage(BaseModel):
    model_config = ConfigDict(extra="ignore")
    message_id: int
    date: int
    chat: TgChat
    from_: TgUser | None = Field(default=None, alias="from")
    text: str | None = Field(default=None, max_length=4096)


class TgCallbackQuery(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: str = Field(max_length=128)
    from_: TgUser = Field(alias="from")
    data: str | None = Field(default=None, max_length=64)
    message: TgMessage | None = None


class TgUpdate(BaseModel):
    model_config = ConfigDict(extra="ignore")
    update_id: int = Field(ge=0, lt=2**53)
    message: TgMessage | None = None
    callback_query: TgCallbackQuery | None = None


class InvalidUpdate(Exception):
    pass


_START_RE = re.compile(r"^/start(?:@\w+)?(?:\s+(\S{1,64}))?\s*$")
_DENY_RE = re.compile(r"^deny:([0-9a-f-]{36})$")


def parse_update(raw: object) -> TgUpdate:
    if not isinstance(raw, dict):
        raise InvalidUpdate("update must be an object")
    try:
        return TgUpdate.model_validate(raw)
    except ValidationError as exc:
        raise InvalidUpdate(f"invalid update: {exc.error_count()} validation errors") from None


def process_update(db: DbSession, tg: TelegramService, update: TgUpdate, source: str) -> str:
    """Process exactly once per ``update_id``. Returns an outcome label."""
    try:
        with db.begin_nested():
            db.add(ProcessedUpdate(update_id=update.update_id, source=source, outcome="processing"))
        db.commit()
    except IntegrityError:
        db.rollback()
        return "duplicate"

    try:
        outcome = _dispatch(db, tg, update)
    except Exception:
        db.rollback()
        log.exception("error processing telegram update")
        outcome = "error"
    row = db.get(ProcessedUpdate, update.update_id)
    if row is not None:
        row.outcome = outcome[:32]
        db.commit()
    return outcome


def _display_name(u: TgUser) -> str:
    return " ".join(p for p in (u.first_name, u.last_name) if p).strip() or (u.username or "Telegram user")


def _dispatch(db: DbSession, tg: TelegramService, update: TgUpdate) -> str:
    app_name = get_settings().app_name
    if update.callback_query is not None:
        cq = update.callback_query
        if cq.from_.is_bot:
            return "ignored_bot"
        m = _DENY_RE.fullmatch(cq.data or "")
        if not m:
            tg.best_effort("answerCallbackQuery", {"callback_query_id": cq.id, "text": "Unknown action."})
            return "ignored_callback"
        ok, msg = challenges.deny_from_telegram(db, tg, m.group(1), cq.from_.id)
        tg.best_effort("answerCallbackQuery", {"callback_query_id": cq.id, "text": msg, "show_alert": ok})
        return "denied" if ok else "deny_rejected"

    msg = update.message
    if msg is None or msg.from_ is None or msg.text is None:
        return "ignored"
    # Only private chats, only humans, and the chat must be the sender's own chat.
    if msg.chat.type != "private" or msg.from_.is_bot or msg.chat.id != msg.from_.id:
        return "ignored_non_private"

    m = _START_RE.fullmatch(msg.text.strip())
    if m and m.group(1):
        return "link_" + linking.claim_from_bot(
            db, tg, m.group(1), telegram_user_id=msg.from_.id, chat_id=msg.chat.id,
            display_name=_display_name(msg.from_), username=msg.from_.username)

    linked = db.scalar(select(TelegramIdentity).where(TelegramIdentity.telegram_user_id == msg.from_.id))
    tg.best_effort("sendMessage", {"chat_id": msg.chat.id, "parse_mode": "HTML",
                                   "text": templates.welcome(app_name, linked is not None)})
    return "welcome"
