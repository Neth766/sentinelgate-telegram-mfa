"""Developer-only Telegram simulator (SG_TELEGRAM_MODE=dev_outbox, non-production).

This router is NOT mounted unless the dev outbox is active, and configuration
validation refuses dev_outbox in production. Simulated updates go through the
exact same validation, idempotency and dispatch path as real webhook/polling
updates; only the transport differs.
"""

from __future__ import annotations

import secrets
import time

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session as DbSession

from app.db import get_db
from app.errors import ApiError
from app.telegram.client import DevOutboxTransport
from app.telegram.service import TelegramService, get_telegram_service
from app.telegram.updates import parse_update, process_update

router = APIRouter(prefix="/api/dev", tags=["dev"])


def _outbox() -> tuple[TelegramService, DevOutboxTransport]:
    tg = get_telegram_service()
    if not isinstance(tg.transport, DevOutboxTransport):
        raise ApiError(404, "not_found", "Not found.")
    return tg, tg.transport


class SimUser(BaseModel):
    telegram_user_id: int = Field(gt=0, lt=2**52)
    first_name: str = Field(default="Dev", max_length=64)
    username: str | None = Field(default=None, max_length=32)


class SimMessage(SimUser):
    text: str = Field(min_length=1, max_length=4096)


class SimCallback(SimUser):
    data: str = Field(min_length=1, max_length=64)
    message_id: int | None = None


class SimFailure(BaseModel):
    kind: str = Field(pattern="^(blocked|transient|rate_limited|unauthorized)$")


def _from(u: SimUser) -> dict:
    d = {"id": u.telegram_user_id, "is_bot": False, "first_name": u.first_name}
    if u.username:
        d["username"] = u.username
    return d


@router.get("/outbox")
def outbox(chat_id: int | None = None):
    _, box = _outbox()
    msgs = [m for m in box.messages if chat_id is None or m.chat_id == chat_id]
    return {"bot_username": box.bot_username, "messages": [
        {"id": m.id, "chat_id": m.chat_id, "text": m.text, "reply_markup": m.reply_markup,
         "created_at": m.created_at, "edited": m.edited} for m in msgs[:100]]}


@router.post("/telegram/message")
def simulate_message(body: SimMessage, db: DbSession = Depends(get_db)):
    tg, _ = _outbox()
    raw = {"update_id": secrets.randbelow(2**40), "message": {
        "message_id": secrets.randbelow(2**31), "date": int(time.time()),
        "chat": {"id": body.telegram_user_id, "type": "private"}, "from": _from(body), "text": body.text}}
    return {"outcome": process_update(db, tg, parse_update(raw), "dev")}


@router.post("/telegram/callback")
def simulate_callback(body: SimCallback, db: DbSession = Depends(get_db)):
    tg, _ = _outbox()
    raw = {"update_id": secrets.randbelow(2**40), "callback_query": {
        "id": str(secrets.randbelow(2**40)), "from": _from(body), "data": body.data}}
    return {"outcome": process_update(db, tg, parse_update(raw), "dev")}


@router.post("/telegram/fail-next")
def fail_next(body: SimFailure):
    _, box = _outbox()
    box.fail_next = body.kind
    return {"status": "armed", "kind": body.kind}
