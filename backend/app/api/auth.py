from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import update
from sqlalchemy.orm import Session as DbSession

from app.api.deps import Auth, any_session, full_session, meta_dep, optional_auth, tg_dep
from app.config import get_settings
from app.db import get_db, utcnow
from app.errors import ApiError, throttled
from app.models import LoginTransaction, OtpChallenge, User
from app.security import csrf, passwords
from app.security.crypto import identifier_key, random_token
from app.security.request_context import RequestMeta
from app.services import auth as auth_svc
from app.services import challenges, ratelimit, recovery, sessions
from app.services.audit import audit
from app.services.notifications import notify
from app.services.policy import get_policy
from app.services.risk import RiskAssessment
from app.telegram.service import TelegramService

router = APIRouter(prefix="/api/auth", tags=["auth"])


class RegisterIn(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=1, max_length=256)
    display_name: str = Field(default="", max_length=64)


class LoginIn(BaseModel):
    identifier: str = Field(min_length=1, max_length=254)
    password: str = Field(min_length=1, max_length=256)


class VerifyIn(BaseModel):
    transaction_id: str = Field(min_length=36, max_length=36)
    challenge_id: str = Field(min_length=36, max_length=36)
    code: str = Field(min_length=1, max_length=12)


class TxIn(BaseModel):
    transaction_id: str = Field(min_length=36, max_length=36)


class RecoveryLoginIn(TxIn):
    recovery_code: str = Field(min_length=8, max_length=32)


class ReauthIn(BaseModel):
    password: str = Field(min_length=1, max_length=256)


class PasswordChangeIn(BaseModel):
    current_password: str = Field(min_length=1, max_length=256)
    new_password: str = Field(min_length=1, max_length=256)


class ResetStartIn(BaseModel):
    identifier: str = Field(min_length=1, max_length=254)


class ResetCompleteIn(BaseModel):
    transaction_id: str = Field(min_length=36, max_length=36)
    challenge_id: str = Field(min_length=36, max_length=36)
    code: str = Field(min_length=1, max_length=12)
    recovery_code: str = Field(min_length=8, max_length=32)
    new_password: str = Field(min_length=1, max_length=256)


def user_payload(db: DbSession, auth: Auth) -> dict:
    u, s = auth.user, auth.session
    return {
        "user": {
            "id": u.public_id, "username": u.username, "email": u.email, "display_name": u.display_name,
            "role": u.role, "mfa_enabled": u.mfa_enabled, "created_at": u.created_at.isoformat(),
            "last_login_at": u.last_login_at.isoformat() if u.last_login_at else None,
            "telegram_linked": u.telegram is not None,
        },
        "session": {
            "id": s.public_id, "mfa_level": s.mfa_level, "expires_at": s.expires_at.isoformat(),
            "reauth_valid": sessions.has_recent_reauth(s),
        },
    }


def _pending(request: Request) -> str | None:
    return request.cookies.get(sessions.cookie_name(sessions.PENDING_COOKIE))


@router.get("/csrf")
def get_csrf(request: Request, response: Response):
    existing = request.cookies.get(sessions.cookie_name(sessions.CSRF_COOKIE))
    token = existing if csrf.valid_token(existing) else csrf.new_token()
    response.set_cookie(sessions.cookie_name(sessions.CSRF_COOKIE), token, path="/", httponly=False,
                        secure=get_settings().cookie_secure, samesite="strict", max_age=86_400)
    return {"csrf_token": token}


@router.get("/config")
def public_config():
    s = get_settings()
    return {"app_name": s.app_name, "telegram_mode": s.telegram_mode, "dev_tools": s.is_dev_outbox,
            "require_mfa": s.require_mfa, "password_min_length": passwords.MIN_LENGTH}


@router.post("/register", status_code=201)
def register(body: RegisterIn, response: Response, db: DbSession = Depends(get_db),
             meta: RequestMeta = Depends(meta_dep)):
    user = auth_svc.register(db, body.username, body.email, body.password, body.display_name, meta)
    level = "enrollment" if get_settings().require_mfa else "password"
    sess, token = sessions.create_session(db, user, level, meta)
    sessions.set_session_cookie(response, token, sess)
    sessions.ensure_device_cookie(response, meta)
    db.commit()
    return {"status": "enrollment_required" if level == "enrollment" else "authenticated",
            **user_payload(db, Auth(sess, user))}


@router.post("/login")
def login(body: LoginIn, response: Response, request: Request, db: DbSession = Depends(get_db),
          meta: RequestMeta = Depends(meta_dep), tg: TelegramService = Depends(tg_dep)):
    # Never reuse a pre-existing session token: any cookie sent with a login
    # request is ignored and a fresh one is minted on success (anti-fixation).
    result = auth_svc.begin_login(db, tg, body.identifier, body.password, meta, response)
    return result


@router.get("/login/transaction/{tx_id}")
def transaction_status(tx_id: str, request: Request, db: DbSession = Depends(get_db)):
    tx = challenges.load_owned_transaction(db, tx_id, _pending(request))
    if tx.status == "pending" and tx.expires_at <= utcnow():
        try:
            challenges.ensure_pending(db, tx)
        except ApiError:
            pass
    user = db.get(User, tx.user_id)
    return auth_svc.transaction_payload(db, tx, user, get_policy(db))


@router.post("/login/verify")
def verify(body: VerifyIn, request: Request, response: Response, db: DbSession = Depends(get_db),
           meta: RequestMeta = Depends(meta_dep), tg: TelegramService = Depends(tg_dep)):
    tx = challenges.load_owned_transaction(db, body.transaction_id, _pending(request))
    ip_lim = ratelimit.hit(db, f"verify:ip:{meta.ip}", 60, 300)
    if not ip_lim.allowed:
        raise throttled(ip_lim.retry_after)
    policy = get_policy(db)
    outcome = challenges.verify(db, tg, tx, body.challenge_id, body.code.strip(), policy, meta)
    if not outcome.ok:
        raise ApiError(400, "invalid_code", "Incorrect verification code.",
                       attempts_remaining=outcome.attempts_remaining)
    user = db.get(User, tx.user_id)
    if user is None or not user.is_active:
        raise ApiError(403, "account_disabled", "This account is disabled.")
    auth_svc.issue_full_session(db, tg, user, "telegram", meta, response)
    return {"status": "authenticated"}


@router.post("/login/resend")
def resend(body: TxIn, request: Request, db: DbSession = Depends(get_db),
           meta: RequestMeta = Depends(meta_dep), tg: TelegramService = Depends(tg_dep)):
    tx = challenges.load_owned_transaction(db, body.transaction_id, _pending(request))
    user = db.get(User, tx.user_id)
    policy = get_policy(db)
    issued = challenges.resend(db, tg, tx, user, policy, meta)
    return auth_svc.transaction_payload(db, tx, user, policy, issued.challenge)


@router.post("/login/recovery")
def recovery_login(body: RecoveryLoginIn, request: Request, response: Response, db: DbSession = Depends(get_db),
                   meta: RequestMeta = Depends(meta_dep), tg: TelegramService = Depends(tg_dep)):
    tx = challenges.load_owned_transaction(db, body.transaction_id, _pending(request))
    challenges.ensure_pending(db, tx)
    user = db.get(User, tx.user_id)
    tx_lim = ratelimit.hit(db, f"recovery:tx:{tx.id}", 5, 3600)
    user_lim = ratelimit.hit(db, f"recovery:user:{user.id}", 10, 3600)
    if not (tx_lim.allowed and user_lim.allowed):
        challenges.lock_transaction(db, tx, meta, "recovery_attempt_limit")
        raise throttled(max(tx_lim.retry_after, 60), "Too many recovery attempts. Please try again later.")
    rc = recovery.find_unused(db, user, body.recovery_code)
    if rc is None:
        audit(db, "recovery.code_failed", severity="warning", outcome="failure", subject_id=user.id, meta=meta,
              details={"transaction": tx.public_id}, commit=True)
        raise ApiError(400, "invalid_recovery_code", "That recovery code is not valid or was already used.")
    if not recovery.consume(db, rc):
        db.rollback()
        raise ApiError(400, "invalid_recovery_code", "That recovery code is not valid or was already used.")
    done = db.execute(update(LoginTransaction).where(LoginTransaction.id == tx.id, LoginTransaction.status == "pending")
                      .values(status="completed", completed_at=utcnow()))
    if done.rowcount != 1:
        db.rollback()
        raise ApiError(400, "invalid_transaction", challenges.INVALID_TX)
    db.execute(update(OtpChallenge).where(OtpChallenge.transaction_id == tx.id, OtpChallenge.status == "pending")
               .values(status="superseded"))
    db.commit()
    left = recovery.remaining(db, user.id)
    audit(db, "recovery.code_used", severity="warning", subject_id=user.id, actor_id=user.id, meta=meta,
          details={"remaining": left}, commit=True)
    notify(db, tg, user, "recovery.code_used", "Recovery code used to sign in",
           f"A recovery code was used from {meta.device_label} (IP {meta.ip}). {left} codes remain. "
           "If this wasn't you, change your password immediately.", severity="warning")
    auth_svc.issue_full_session(db, tg, user, "recovery_code", meta, response)
    return {"status": "authenticated", "recovery_codes_remaining": left}


@router.post("/login/cancel")
def cancel(body: TxIn, request: Request, response: Response, db: DbSession = Depends(get_db)):
    tx = challenges.load_owned_transaction(db, body.transaction_id, _pending(request))
    db.execute(update(LoginTransaction).where(LoginTransaction.id == tx.id, LoginTransaction.status == "pending")
               .values(status="cancelled"))
    db.execute(update(OtpChallenge).where(OtpChallenge.transaction_id == tx.id, OtpChallenge.status == "pending")
               .values(status="superseded"))
    db.commit()
    sessions.clear_cookie(response, sessions.PENDING_COOKIE)
    return {"status": "cancelled"}


@router.post("/logout")
def logout(response: Response, auth: Auth | None = Depends(optional_auth), db: DbSession = Depends(get_db),
           meta: RequestMeta = Depends(meta_dep)):
    if auth:
        sessions.revoke(db, auth.session, "logout")
        audit(db, "session.logout", subject_id=auth.user.id, actor_id=auth.user.id, meta=meta)
        db.commit()
    sessions.clear_cookie(response, sessions.SESSION_COOKIE)
    return {"status": "signed_out"}


@router.get("/me")
def me(auth: Auth = Depends(any_session), db: DbSession = Depends(get_db)):
    return user_payload(db, auth)


@router.post("/reauth")
def reauth(body: ReauthIn, auth: Auth = Depends(any_session), db: DbSession = Depends(get_db),
           meta: RequestMeta = Depends(meta_dep)):
    lim = ratelimit.hit(db, f"reauth:user:{auth.user.id}", 10, 900)
    if not lim.allowed:
        raise throttled(lim.retry_after)
    if not passwords.verify_password(auth.user.password_hash, body.password):
        audit(db, "session.reauth_failed", severity="warning", outcome="failure", subject_id=auth.user.id,
              actor_id=auth.user.id, meta=meta, commit=True)
        raise ApiError(400, "invalid_password", "Incorrect password.", fields={"password": "Incorrect password."})
    auth.session.reauth_at = utcnow()
    audit(db, "session.reauth", subject_id=auth.user.id, actor_id=auth.user.id, meta=meta)
    db.commit()
    return {"status": "ok", "reauth_valid_until_minutes": get_settings().reauth_window_minutes}


@router.post("/password/change")
def change_password(body: PasswordChangeIn, response: Response, auth: Auth = Depends(full_session),
                    db: DbSession = Depends(get_db), meta: RequestMeta = Depends(meta_dep),
                    tg: TelegramService = Depends(tg_dep)):
    lim = ratelimit.hit(db, f"pwchange:user:{auth.user.id}", 10, 3600)
    if not lim.allowed:
        raise throttled(lim.retry_after)
    if not passwords.verify_password(auth.user.password_hash, body.current_password):
        audit(db, "account.password_change_failed", severity="warning", outcome="failure",
              subject_id=auth.user.id, actor_id=auth.user.id, meta=meta, commit=True)
        raise ApiError(400, "invalid_password", "Current password is incorrect.",
                       fields={"current_password": "Incorrect password."})
    probs = passwords.password_problems(body.new_password, username=auth.user.username, email=auth.user.email)
    if probs:
        raise ApiError(422, "validation_error", "Please choose a stronger password.",
                       fields={"new_password": " ".join(probs)})
    user = auth.user
    user.password_hash = passwords.hash_password(body.new_password)
    user.password_changed_at = utcnow()
    revoked = sessions.revoke_all(db, user.id, "password_changed", except_id=auth.session.id)
    new_sess, token = sessions.rotate(db, auth.session, user, auth.session.mfa_level, meta, "password_changed")
    new_sess.reauth_at = utcnow()
    sessions.set_session_cookie(response, token, new_sess)
    audit(db, "account.password_changed", severity="warning", subject_id=user.id, actor_id=user.id, meta=meta,
          details={"other_sessions_revoked": revoked})
    db.commit()
    notify(db, tg, user, "account.password_changed", "Password changed",
           f"Your password was changed from {meta.device_label}. {revoked} other session(s) were signed out.",
           severity="warning")
    return {"status": "ok", "sessions_revoked": revoked}


@router.post("/password/reset/start")
def reset_start(body: ResetStartIn, response: Response, db: DbSession = Depends(get_db),
                meta: RequestMeta = Depends(meta_dep), tg: TelegramService = Depends(tg_dep)):
    """Password reset requires BOTH a Telegram OTP and a recovery code.

    The response is identical whether or not the account exists.
    """
    policy = get_policy(db)
    lim = ratelimit.hit(db, f"reset:ip:{meta.ip}", 10, 3600)
    if not lim.allowed:
        raise throttled(lim.retry_after)
    user = auth_svc.find_user(db, body.identifier)
    id_lim = ratelimit.hit(db, f"reset:id:{identifier_key(body.identifier)}", 3, 3600)
    generic = {"status": "code_sent_if_eligible",
               "message": "If this account exists and has Telegram linked, a verification code was sent."}
    if user is None or not user.is_active or not user.mfa_enabled or user.telegram is None or not id_lim.allowed:
        sessions.set_pending_cookie(response, random_token(32), policy.login_transaction_ttl_seconds)
        audit(db, "recovery.reset_requested", outcome="failure", subject_id=user.id if user else None, meta=meta,
              details={"eligible": False}, commit=True)
        return {**generic, "transaction_id": str(uuid.uuid4()), "challenge_id": str(uuid.uuid4())}
    tx, binding = challenges.create_transaction(db, user, meta, policy, RiskAssessment(), purpose="password_reset")
    sessions.set_pending_cookie(response, binding, policy.login_transaction_ttl_seconds)
    db.commit()
    issued = challenges.issue_challenge(db, tg, tx, user, policy, meta)
    audit(db, "recovery.reset_requested", severity="warning", subject_id=user.id, meta=meta,
          details={"eligible": True, "transaction": tx.public_id}, commit=True)
    return {**generic, "transaction_id": tx.public_id, "challenge_id": issued.challenge.public_id}


@router.post("/password/reset/complete")
def reset_complete(body: ResetCompleteIn, request: Request, response: Response, db: DbSession = Depends(get_db),
                   meta: RequestMeta = Depends(meta_dep), tg: TelegramService = Depends(tg_dep)):
    tx = challenges.load_owned_transaction(db, body.transaction_id, _pending(request), purpose="password_reset")
    user = db.get(User, tx.user_id)
    probs = passwords.password_problems(body.new_password, username=user.username, email=user.email)
    if probs:
        raise ApiError(422, "validation_error", "Please choose a stronger password.",
                       fields={"new_password": " ".join(probs)})
    rlim = ratelimit.hit(db, f"recovery:user:{user.id}", 10, 3600)
    if not rlim.allowed:
        challenges.lock_transaction(db, tx, meta, "reset_attempt_limit")
        raise throttled(rlim.retry_after)
    found: dict = {}

    def recovery_ok() -> bool:
        rc = recovery.find_unused(db, user, body.recovery_code)
        found["rc"] = rc
        return rc is not None

    policy = get_policy(db)
    outcome = challenges.verify(db, tg, tx, body.challenge_id, body.code.strip(), policy, meta, extra_check=recovery_ok)
    if not outcome.ok:
        raise ApiError(400, "verification_failed", "The verification code or recovery code is incorrect.",
                       attempts_remaining=outcome.attempts_remaining)
    if not recovery.consume(db, found["rc"]):
        db.rollback()
        raise ApiError(400, "invalid_recovery_code", "That recovery code was already used.")
    user.password_hash = passwords.hash_password(body.new_password)
    user.password_changed_at = utcnow()
    revoked = sessions.revoke_all(db, user.id, "password_reset")
    audit(db, "account.password_reset", severity="critical", subject_id=user.id, actor_id=user.id, meta=meta,
          details={"sessions_revoked": revoked})
    db.commit()
    sessions.clear_cookie(response, sessions.PENDING_COOKIE)
    notify(db, tg, user, "account.password_reset", "Password reset",
           f"Your password was reset using Telegram verification and a recovery code from {meta.device_label} "
           f"(IP {meta.ip}). All sessions were signed out.", severity="critical")
    return {"status": "password_reset"}


# used for "who am I" polling during enrollment
@router.get("/session-check")
def session_check(auth: Auth | None = Depends(optional_auth)):
    return {"authenticated": auth is not None, "mfa_level": auth.session.mfa_level if auth else None}

