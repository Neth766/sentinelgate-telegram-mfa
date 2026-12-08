"""Secure Telegram account linking.

Flow (THREAT_MODEL.md §Linking):
1. Authenticated web session requests a link -> single-use random token (stored
   as HMAC), bound to the user *and* the session, short TTL.
2. User opens t.me/<bot>?start=<token>. The bot update (authenticated by the
   webhook secret or by our own getUpdates call) carries the immutable numeric
   ``from.id``. We never accept a Telegram id from the browser.
3. The request becomes ``claimed`` and the bot sends a confirmation code to that
   Telegram chat.
4. The user enters the code in the *same* web session -> proves the person in
   the browser controls the Telegram account that claimed the token. Only then
   is the identity bound (unique numeric id across all accounts).
"""

from __future__ import annotations

from datetime import timedelta

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session as DbSession

from app.config import get_settings
from app.db import utcnow
from app.errors import ApiError
from app.models import Session, TelegramIdentity, TelegramLinkRequest, User
from app.security.crypto import generate_numeric_code, hash_token, looks_like_token, mac_code, random_token, verify_code
from app.services import ratelimit
from app.services.audit import audit
from app.services.policy import SecurityPolicy
from app.telegram import templates
from app.telegram.service import TelegramService

LINK_PURPOSE = "link-confirm"
MAX_CONFIRM_ATTEMPTS = 5


def mask_account(user: User) -> str:
    u = user.username
    return u[:2] + "•" * max(len(u) - 3, 1) + u[-1:] if len(u) > 3 else u[0] + "••"


def mask_telegram_id(tid: int | None) -> str:
    if tid is None:
        return ""
    s = str(tid)
    return "•" * max(len(s) - 4, 2) + s[-4:]


def start_link(db: DbSession, user: User, sess: Session, policy: SecurityPolicy) -> tuple[TelegramLinkRequest, str]:
    if user.telegram is not None:
        raise ApiError(409, "already_linked",
                       "A Telegram account is already linked. Unlink it first (requires re-authentication).")
    lim = ratelimit.hit(db, f"link:start:{user.id}", 10, 3600)
    if not lim.allowed:
        raise ApiError(429, "rate_limited", "Too many linking requests. Try again later.",
                       retry_after=lim.retry_after)
    db.execute(update(TelegramLinkRequest).where(
        TelegramLinkRequest.user_id == user.id,
        TelegramLinkRequest.status.in_(("pending", "claimed"))).values(status="cancelled"))
    token = random_token(32)
    now = utcnow()
    req = TelegramLinkRequest(user_id=user.id, session_id=sess.id, token_hash=hash_token(token, "link"),
                              status="pending", created_at=now,
                              expires_at=now + timedelta(seconds=policy.link_token_ttl_seconds))
    db.add(req)
    db.commit()
    return req, token


def expire_if_needed(db: DbSession, req: TelegramLinkRequest) -> None:
    if req.status in ("pending", "claimed") and req.expires_at <= utcnow():
        db.execute(update(TelegramLinkRequest).where(
            TelegramLinkRequest.id == req.id,
            TelegramLinkRequest.status.in_(("pending", "claimed"))).values(status="expired"))
        db.commit()
        req.status = "expired"


def claim_from_bot(db: DbSession, tg: TelegramService, token: str, *, telegram_user_id: int, chat_id: int,
                   display_name: str, username: str | None) -> str:
    """Called for ``/start <token>`` in a private chat. Returns an outcome label."""
    app_name = get_settings().app_name
    if not looks_like_token(token):
        tg.best_effort("sendMessage", {"chat_id": chat_id, "text": templates.link_rejected(app_name),
                                       "parse_mode": "HTML"})
        return "malformed_token"
    req = db.scalar(select(TelegramLinkRequest).where(TelegramLinkRequest.token_hash == hash_token(token, "link")))
    if req is not None:
        expire_if_needed(db, req)
    if req is None or req.status != "pending":
        audit(db, "telegram.link_token_rejected", severity="warning", outcome="failure",
              subject_id=req.user_id if req else None,
              details={"reason": "unknown" if req is None else f"status_{req.status}",
                       "telegram_user": mask_telegram_id(telegram_user_id)}, commit=True)
        tg.best_effort("sendMessage", {"chat_id": chat_id, "text": templates.link_rejected(app_name),
                                       "parse_mode": "HTML"})
        return "rejected"

    existing = db.scalar(select(TelegramIdentity).where(TelegramIdentity.telegram_user_id == telegram_user_id))
    if existing is not None:
        db.execute(update(TelegramLinkRequest).where(TelegramLinkRequest.id == req.id,
                                                     TelegramLinkRequest.status == "pending").values(status="rejected"))
        db.commit()
        audit(db, "telegram.link_duplicate_identity", severity="warning", outcome="failure",
              subject_id=req.user_id, details={"telegram_user": mask_telegram_id(telegram_user_id)}, commit=True)
        tg.best_effort("sendMessage", {"chat_id": chat_id, "text": templates.link_duplicate(app_name),
                                       "parse_mode": "HTML"})
        return "duplicate_identity"

    code = generate_numeric_code(6)
    # Compare-and-set: a replayed or concurrent claim of the same token loses.
    res = db.execute(update(TelegramLinkRequest).where(
        TelegramLinkRequest.id == req.id, TelegramLinkRequest.status == "pending",
    ).values(status="claimed", claimed_at=utcnow(), claimed_telegram_user_id=telegram_user_id,
             claimed_chat_id=chat_id, claimed_display_name=display_name[:128],
             claimed_username=(username or None) and username[:64],
             confirm_code_hash=mac_code(LINK_PURPOSE, req.public_id, code)))
    if res.rowcount != 1:
        db.rollback()
        return "rejected"
    db.commit()
    user = db.get(User, req.user_id)
    audit(db, "telegram.link_claimed", subject_id=req.user_id,
          details={"telegram_user": mask_telegram_id(telegram_user_id), "link": req.public_id}, commit=True)
    tg.send(db, chat_id=chat_id, kind="link_confirm", user_id=req.user_id, protect=True,
            idempotency_key=f"link:{req.public_id}",
            text=templates.link_confirmation(app_name=app_name, code=code,
                                             account_hint=mask_account(user), expires_at=req.expires_at))
    return "claimed"


def get_owned(db: DbSession, user: User, sess: Session, link_public_id: str) -> TelegramLinkRequest:
    req = db.scalar(select(TelegramLinkRequest).where(TelegramLinkRequest.public_id == link_public_id))
    # Strict ownership: same user AND the same session that started the link.
    if req is None or req.user_id != user.id or req.session_id != sess.id:
        raise ApiError(404, "link_not_found", "Linking request not found.")
    expire_if_needed(db, req)
    return req


def confirm(db: DbSession, user: User, sess: Session, link_public_id: str, code: str) -> TelegramIdentity:
    req = get_owned(db, user, sess, link_public_id)
    if req.status == "pending":
        raise ApiError(400, "link_not_claimed", "Open the bot in Telegram first, then enter the code it sends you.")
    if req.status != "claimed":
        raise ApiError(400, f"link_{req.status}", "This linking request is no longer valid. Start again.")
    res = db.execute(update(TelegramLinkRequest).where(
        TelegramLinkRequest.id == req.id, TelegramLinkRequest.status == "claimed",
        TelegramLinkRequest.confirm_attempts < MAX_CONFIRM_ATTEMPTS,
    ).values(confirm_attempts=TelegramLinkRequest.confirm_attempts + 1))
    db.commit()
    if res.rowcount != 1:
        db.execute(update(TelegramLinkRequest).where(TelegramLinkRequest.id == req.id,
                                                     TelegramLinkRequest.status == "claimed").values(status="failed"))
        db.commit()
        raise ApiError(400, "link_failed", "Too many incorrect codes. Start a new linking request.")
    db.refresh(req)
    if not (code and code.isdigit() and req.confirm_code_hash
            and verify_code(LINK_PURPOSE, req.public_id, code, req.confirm_code_hash)):
        remaining = MAX_CONFIRM_ATTEMPTS - req.confirm_attempts
        audit(db, "telegram.link_confirm_failed", severity="warning", outcome="failure", subject_id=user.id,
              details={"link": req.public_id, "remaining": remaining}, commit=True)
        if remaining <= 0:
            db.execute(update(TelegramLinkRequest).where(TelegramLinkRequest.id == req.id)
                       .values(status="failed"))
            db.commit()
            raise ApiError(400, "link_failed", "Too many incorrect codes. Start a new linking request.")
        raise ApiError(400, "invalid_code", "Incorrect confirmation code.", attempts_remaining=remaining)

    if user.telegram is not None:
        raise ApiError(409, "already_linked", "A Telegram account is already linked.")
    res = db.execute(update(TelegramLinkRequest).where(
        TelegramLinkRequest.id == req.id, TelegramLinkRequest.status == "claimed",
    ).values(status="confirmed", completed_at=utcnow()))
    if res.rowcount != 1:
        db.rollback()
        raise ApiError(400, "link_invalid", "This linking request is no longer valid.")
    ident = TelegramIdentity(user_id=user.id, telegram_user_id=req.claimed_telegram_user_id,
                             chat_id=req.claimed_chat_id, display_name=req.claimed_display_name or "",
                             username=req.claimed_username, delivery_status="ok")
    db.add(ident)
    user.mfa_enabled = True
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        db.execute(update(TelegramLinkRequest).where(TelegramLinkRequest.id == req.id).values(status="rejected"))
        db.commit()
        raise ApiError(409, "duplicate_identity",
                       "This Telegram account is already linked to another account.") from None
    db.refresh(user)
    return ident


def link_status_payload(req: TelegramLinkRequest) -> dict:
    return {
        "link_id": req.public_id,
        "status": req.status,
        "expires_at": req.expires_at.isoformat(),
        "telegram": None if req.status not in ("claimed", "confirmed") else {
            "display_name": req.claimed_display_name,
            "username": req.claimed_username,
            "id_hint": mask_telegram_id(req.claimed_telegram_user_id),
        },
        "attempts_remaining": max(MAX_CONFIRM_ATTEMPTS - req.confirm_attempts, 0),
    }
