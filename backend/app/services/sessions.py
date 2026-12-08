"""Server-side sessions.

- Cookie holds a 256-bit random token; the DB stores only its HMAC.
- A brand-new token is minted on every privilege change (login, MFA upgrade,
  unlink downgrade), so a token planted before login is never elevated
  (session fixation defence).
- Idle and absolute timeouts; explicit revocation with reasons.
"""

from __future__ import annotations

from datetime import timedelta

from fastapi import Response
from sqlalchemy import select, update
from sqlalchemy.orm import Session as DbSession

from app.config import get_settings
from app.db import utcnow
from app.models import Session, User
from app.security.crypto import hash_token, looks_like_token, random_token
from app.security.request_context import DEVICE_COOKIE, RequestMeta

FULL_LEVELS = ("telegram", "recovery_code", "password")


def cookie_name(base: str) -> str:
    # __Host- prefix: Secure, Path=/, no Domain — prevents subdomain cookie injection.
    return f"__Host-{base}" if get_settings().cookie_secure else base


SESSION_COOKIE = "sg_session"
PENDING_COOKIE = "sg_pending"
CSRF_COOKIE = "sg_csrf"


def _set_cookie(response: Response, name: str, value: str, max_age: int, *, http_only: bool = True) -> None:
    response.set_cookie(
        cookie_name(name), value, max_age=max_age, path="/", httponly=http_only,
        secure=get_settings().cookie_secure, samesite="lax",
    )


def clear_cookie(response: Response, name: str) -> None:
    response.delete_cookie(cookie_name(name), path="/", secure=get_settings().cookie_secure,
                           httponly=True, samesite="lax")


def create_session(db: DbSession, user: User, mfa_level: str, meta: RequestMeta) -> tuple[Session, str]:
    s = get_settings()
    token = random_token(32)
    now = utcnow()
    lifetime = (timedelta(minutes=s.enrollment_session_minutes) if mfa_level == "enrollment"
                else timedelta(hours=s.session_absolute_hours))
    sess = Session(
        token_hash=hash_token(token, "session"), user_id=user.id, mfa_level=mfa_level,
        created_at=now, last_seen_at=now, expires_at=now + lifetime,
        # A fresh primary-factor login counts as recent re-authentication.
        reauth_at=now, ip=meta.ip, user_agent=meta.user_agent, device_label=meta.device_label,
        device_hash=meta.device_hash,
    )
    db.add(sess)
    db.flush()
    return sess, token


def set_session_cookie(response: Response, token: str, sess: Session) -> None:
    max_age = int((sess.expires_at - utcnow()).total_seconds())
    _set_cookie(response, SESSION_COOKIE, token, max(max_age, 60))


def set_pending_cookie(response: Response, token: str, ttl: int) -> None:
    _set_cookie(response, PENDING_COOKIE, token, ttl)


def ensure_device_cookie(response: Response, meta: RequestMeta) -> str:
    """Long-lived random device identifier (a risk signal, never proof of identity)."""
    if meta.device_token:
        return meta.device_token
    token = random_token(24)
    _set_cookie(response, DEVICE_COOKIE, token, 365 * 86_400)
    return token


def is_active(sess: Session) -> bool:
    s = get_settings()
    now = utcnow()
    if sess.revoked_at is not None or sess.expires_at <= now:
        return False
    return now - sess.last_seen_at <= timedelta(minutes=s.session_idle_minutes)


def resolve(db: DbSession, token: str | None) -> Session | None:
    if not token or not looks_like_token(token):
        return None
    sess = db.scalar(select(Session).where(Session.token_hash == hash_token(token, "session")))
    if sess is None or not is_active(sess):
        return None
    now = utcnow()
    if (now - sess.last_seen_at).total_seconds() > 30:
        sess.last_seen_at = now
        db.commit()
    return sess


def revoke(db: DbSession, sess: Session, reason: str) -> None:
    if sess.revoked_at is None:
        sess.revoked_at = utcnow()
        sess.revoked_reason = reason


def revoke_all(db: DbSession, user_id: int, reason: str, *, except_id: int | None = None) -> int:
    q = update(Session).where(Session.user_id == user_id, Session.revoked_at.is_(None))
    if except_id is not None:
        q = q.where(Session.id != except_id)
    res = db.execute(q.values(revoked_at=utcnow(), revoked_reason=reason))
    return res.rowcount or 0


def rotate(db: DbSession, old: Session, user: User, new_level: str, meta: RequestMeta,
           reason: str = "rotated") -> tuple[Session, str]:
    revoke(db, old, reason)
    new, token = create_session(db, user, new_level, meta)
    new.reauth_at = old.reauth_at
    return new, token


def has_recent_reauth(sess: Session) -> bool:
    if sess.reauth_at is None:
        return False
    return utcnow() - sess.reauth_at <= timedelta(minutes=get_settings().reauth_window_minutes)


def active_sessions_query(user_id: int):
    s = get_settings()
    now = utcnow()
    return select(Session).where(
        Session.user_id == user_id, Session.revoked_at.is_(None), Session.expires_at > now,
        Session.last_seen_at > now - timedelta(minutes=s.session_idle_minutes),
    )
