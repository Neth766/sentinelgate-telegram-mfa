from __future__ import annotations

from dataclasses import dataclass

from fastapi import Depends, Request
from sqlalchemy.orm import Session as DbSession

from app.db import get_db
from app.errors import ApiError
from app.models import Session, User
from app.security.request_context import RequestMeta, get_request_meta
from app.services import sessions
from app.telegram.service import TelegramService, get_telegram_service


def meta_dep(request: Request) -> RequestMeta:
    return get_request_meta(request)


def tg_dep() -> TelegramService:
    return get_telegram_service()


@dataclass
class Auth:
    session: Session
    user: User

    @property
    def is_full(self) -> bool:
        return self.session.mfa_level in sessions.FULL_LEVELS


def _load(request: Request, db: DbSession) -> Auth | None:
    token = request.cookies.get(sessions.cookie_name(sessions.SESSION_COOKIE))
    sess = sessions.resolve(db, token)
    if sess is None:
        return None
    user = db.get(User, sess.user_id)
    if user is None or not user.is_active:
        return None
    return Auth(sess, user)


def optional_auth(request: Request, db: DbSession = Depends(get_db)) -> Auth | None:
    return _load(request, db)


def any_session(request: Request, db: DbSession = Depends(get_db)) -> Auth:
    """Enrollment or full session (used by the Telegram linking wizard)."""
    auth = _load(request, db)
    if auth is None:
        raise ApiError(401, "unauthenticated", "Please sign in.")
    return auth


def full_session(auth: Auth = Depends(any_session)) -> Auth:
    if not auth.is_full:
        raise ApiError(403, "mfa_enrollment_required",
                       "Link your Telegram account to finish setting up two-factor authentication.")
    return auth


def admin_session(auth: Auth = Depends(full_session)) -> Auth:
    if auth.user.role != "admin":
        raise ApiError(403, "forbidden", "Administrator access required.")
    return auth


def require_reauth(auth: Auth) -> None:
    if not sessions.has_recent_reauth(auth.session):
        raise ApiError(403, "reauth_required", "Please confirm your password to continue.")
