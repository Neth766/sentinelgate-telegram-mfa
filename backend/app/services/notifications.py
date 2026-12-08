"""User security notifications: persisted in-app and mirrored to Telegram (best effort)."""

from __future__ import annotations

import logging

from sqlalchemy.orm import Session as DbSession

from app.config import get_settings
from app.models import Notification, User
from app.telegram import templates
from app.telegram.service import TelegramService

log = logging.getLogger("sentinelgate.notify")


def notify(db: DbSession, tg: TelegramService | None, user: User, kind: str, title: str, body: str,
           *, severity: str = "info", telegram: bool = True, chat_id: int | None = None) -> Notification:
    n = Notification(user_id=user.id, kind=kind, title=title, body=body, severity=severity)
    db.add(n)
    db.flush()
    target_chat = chat_id if chat_id is not None else (user.telegram.chat_id if user.telegram else None)
    if telegram and tg is not None and target_chat is not None:
        # Delivery failures are recorded + audited by the delivery engine; a
        # notification failure must not break the user's primary operation.
        tg.send(db, chat_id=target_chat, kind=f"notify:{kind}", user_id=user.id,
                text=templates.notification(get_settings().app_name, title, body),
                idempotency_key=f"notify:{n.public_id}")
    db.commit()
    return n
