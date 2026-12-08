"""Authentication orchestration: registration, primary factor, second factor, completion."""

from __future__ import annotations

import json
import re
import unicodedata

from fastapi import Response
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session as DbSession

from app.config import get_settings
from app.db import utcnow
from app.errors import ApiError, invalid_credentials, throttled
from app.models import KnownDevice, LoginTransaction, User
from app.security import passwords
from app.security.crypto import identifier_key
from app.security.request_context import RequestMeta
from app.services import challenges, ratelimit, recovery, sessions
from app.services.audit import audit
from app.services.notifications import notify
from app.services.policy import SecurityPolicy, get_policy
from app.services.risk import assess, known_device
from app.telegram.service import TelegramService

USERNAME_RE = re.compile(r"^[a-z0-9](?:[a-z0-9._-]{1,30}[a-z0-9])$")
EMAIL_RE = re.compile(r"^[^@\s]{1,64}@[^@\s]+\.[^@\s]{2,}$")


def normalize_username(u: str) -> str:
    return unicodedata.normalize("NFKC", u or "").strip().lower()


def normalize_email(e: str) -> str:
    return (e or "").strip().lower()


def find_user(db: DbSession, identifier: str) -> User | None:
    ident = normalize_username(identifier)
    if not ident or len(ident) > 254:
        return None
    return db.scalar(select(User).where(or_(User.username == ident, User.email == ident)))


def register(db: DbSession, username: str, email: str, password: str, display_name: str,
             meta: RequestMeta) -> User:
    policy = get_policy(db)
    lim = ratelimit.hit(db, f"register:ip:{meta.ip}", policy.register_ip_limit_per_hour, 3600)
    if not lim.allowed:
        raise throttled(lim.retry_after, "Too many registrations from this network. Try again later.")
    uname, mail = normalize_username(username), normalize_email(email)
    fields: dict[str, str] = {}
    if not USERNAME_RE.fullmatch(uname):
        fields["username"] = "3-32 characters: lowercase letters, digits, dot, dash or underscore."
    if not EMAIL_RE.fullmatch(mail) or len(mail) > 254:
        fields["email"] = "Enter a valid email address."
    probs = passwords.password_problems(password, username=uname, email=mail)
    if probs:
        fields["password"] = " ".join(probs)
    if fields:
        raise ApiError(422, "validation_error", "Please correct the highlighted fields.", fields=fields)
    taken = db.scalar(select(User).where(or_(User.username == uname, User.email == mail)))
    if taken is not None:
        # Registration necessarily reveals that an identifier is taken; it is rate limited.
        fld = "username" if taken.username == uname else "email"
        raise ApiError(409, "identifier_taken", "That username or email is already registered.",
                       fields={fld: "Already registered."})
    is_first = (db.scalar(select(func.count()).select_from(User).where(User.is_demo.is_(False))) or 0) == 0
    user = User(username=uname, email=mail, display_name=(display_name or uname).strip()[:64],
                password_hash=passwords.hash_password(password), role="user")
    db.add(user)
    db.flush()
    audit(db, "account.registered", subject_id=user.id, actor_id=user.id, meta=meta,
          details={"first_user": is_first})
    db.commit()
    return user


def issue_full_session(db: DbSession, tg: TelegramService | None, user: User, mfa_level: str,
                       meta: RequestMeta, response: Response) -> None:
    """Create an authenticated session after the complete login ceremony."""
    sess, token = sessions.create_session(db, user, mfa_level, meta)
    sessions.set_session_cookie(response, token, sess)
    sessions.clear_cookie(response, sessions.PENDING_COOKIE)
    device_token = sessions.ensure_device_cookie(response, meta)
    from app.security.crypto import hash_token

    device_hash = meta.device_hash or hash_token(device_token, "device")
    sess.device_hash = device_hash
    dev = known_device(db, user.id, device_hash)
    new_device = dev is None
    if new_device:
        db.add(KnownDevice(user_id=user.id, device_hash=device_hash, label=meta.device_label, last_ip=meta.ip))
    else:
        dev.last_seen_at, dev.last_ip, dev.label = utcnow(), meta.ip, meta.device_label
    user.last_login_at = utcnow()
    audit(db, "login.success", subject_id=user.id, actor_id=user.id, meta=meta,
          details={"method": mfa_level, "new_device": new_device, "session": sess.public_id})
    db.commit()
    when = utcnow().strftime("%Y-%m-%d %H:%M UTC")
    body = f"{meta.device_label} · IP {meta.ip} · {when}."
    if new_device:
        notify(db, tg, user, "login.new_device", "New device signed in",
               body + " If this wasn't you, revoke the session and change your password.", severity="warning")
    else:
        notify(db, tg, user, "login.success", "Successful sign-in", body)


def begin_login(db: DbSession, tg: TelegramService, identifier: str, password: str, meta: RequestMeta,
                response: Response) -> dict:
    policy = get_policy(db)
    ip_lim = ratelimit.hit(db, f"login:ip:{meta.ip}", policy.login_ip_limit_per_15min, 900)
    if not ip_lim.allowed:
        audit(db, "login.ip_rate_limited", severity="warning", outcome="failure", meta=meta, commit=True)
        raise throttled(ip_lim.retry_after)

    user = find_user(db, identifier)
    id_key = identifier_key(identifier)
    # Device-bound throttle key (OWASP "device cookies"): a user on a device that
    # previously completed MFA is not slowed down by an attacker hammering the
    # same identifier from elsewhere — limits account-lockout DoS.
    trusted = user is not None and known_device(db, user.id, meta.device_hash) is not None
    throttle_key = f"login:dev:{meta.device_hash[:16]}:{id_key}" if trusted else f"login:id:{id_key}"
    wait = ratelimit.throttle_check(db, throttle_key)
    if wait:
        raise throttled(wait)

    ok = passwords.verify_password(user.password_hash if user else None, password or "")
    if not ok:
        delay = ratelimit.throttle_failure(db, throttle_key, policy.login_failures_before_delay)
        audit(db, "login.password_failed", severity="warning", outcome="failure",
              subject_id=user.id if user else None, meta=meta,
              details={"known_account": user is not None, "delay_applied": delay}, commit=True)
        raise invalid_credentials()

    assert user is not None
    recent = ratelimit.recent_failures(db, throttle_key)
    ratelimit.throttle_reset(db, throttle_key)
    if not user.is_active:
        audit(db, "login.blocked_disabled", severity="warning", outcome="failure", subject_id=user.id,
              meta=meta, commit=True)
        raise ApiError(403, "account_disabled", "This account is disabled. Contact your administrator.")
    if passwords.needs_rehash(user.password_hash):
        user.password_hash = passwords.hash_password(password)
        db.commit()

    if not user.mfa_enabled:
        level = "enrollment" if get_settings().require_mfa else "password"
        sess, token = sessions.create_session(db, user, level, meta)
        sessions.set_session_cookie(response, token, sess)
        audit(db, "login.enrollment_session" if level == "enrollment" else "login.success",
              subject_id=user.id, actor_id=user.id, meta=meta, details={"method": "password"})
        db.commit()
        return {"status": "enrollment_required" if level == "enrollment" else "authenticated"}

    otp_fail = ratelimit.peek(db, f"otpfail:user:{user.id}", 3600)
    if otp_fail >= policy.account_otp_failures_per_hour:
        audit(db, "login.blocked_otp_lockout", severity="warning", outcome="failure", subject_id=user.id,
              meta=meta, commit=True)
        raise throttled(900, "Too many failed verification attempts on this account. Try again later.")

    risk = assess(db, user, meta, recent)
    tx, binding = challenges.create_transaction(db, user, meta, policy, risk)
    sessions.set_pending_cookie(response, binding, policy.login_transaction_ttl_seconds)
    audit(db, "login.password_verified", subject_id=user.id, meta=meta,
          details={"transaction": tx.public_id, "risk_score": risk.score, "risk": risk.reasons})
    if risk.level == "high":
        audit(db, "login.suspicious", severity="warning", subject_id=user.id, meta=meta,
              details={"transaction": tx.public_id, "risk_score": risk.score, "risk": risk.reasons})
    db.commit()
    issued = challenges.issue_challenge(db, tg, tx, user, policy, meta)
    return {"status": "mfa_required", **transaction_payload(db, tx, user, policy, issued.challenge)}


def transaction_payload(db: DbSession, tx: LoginTransaction, user: User, policy: SecurityPolicy,
                        ch=None) -> dict:
    ch = ch or challenges.current_challenge(db, tx)
    delivery = None
    if ch is not None and ch.delivery_id:
        from app.models import TelegramDelivery

        d = db.get(TelegramDelivery, ch.delivery_id)
        delivery = {"status": d.status, "error_class": d.error_class} if d else None
    resend_at = (ch.created_at.timestamp() + policy.resend_cooldown_seconds) if ch else 0
    ident = user.telegram
    return {
        "transaction_id": tx.public_id,
        "transaction_status": tx.status,
        "expires_at": tx.expires_at.isoformat(),
        "risk": json.loads(tx.risk_reasons or "[]"),
        "challenge": None if ch is None else {
            "id": ch.public_id, "status": ch.status, "expires_at": ch.expires_at.isoformat(),
            "attempts_remaining": max(ch.max_attempts - ch.attempts, 0),
            "resend_available_at": resend_at,
            "resends_remaining": max(policy.max_resends_per_transaction - tx.resend_count, 0),
            "delivery": delivery,
        },
        "telegram_hint": (f"@{ident.username}" if ident and ident.username else
                          (ident.display_name if ident else None)),
        "recovery_codes_available": recovery.remaining(db, user.id) > 0,
    }
