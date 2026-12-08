"""Administrative security operations. Every mutating action requires an admin
session with recent re-authentication, a reason, and produces an audit event.
There is deliberately no endpoint that bypasses a user's second factor."""

from __future__ import annotations

import json
import time
from datetime import timedelta

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import and_, func, or_, select, text
from sqlalchemy.orm import Session as DbSession

from app.api.account import event_out, session_out
from app.api.deps import Auth, admin_session, meta_dep, require_reauth, tg_dep
from app.config import get_settings
from app.db import get_db, utcnow
from app.errors import ApiError
from app.models import (
    AuditEvent,
    KnownDevice,
    LoginTransaction,
    OtpChallenge,
    Session,
    TelegramDelivery,
    TelegramIdentity,
    User,
)
from app.security.request_context import RequestMeta
from app.services import recovery, sessions
from app.services.audit import audit
from app.services.linking import mask_telegram_id
from app.services.notifications import notify
from app.services.policy import EDITABLE_KEYS, SecurityPolicy, get_policy, update_policy
from app.telegram.service import TelegramService

router = APIRouter(prefix="/api/admin", tags=["admin"])

FAILED_AUTH_TYPES = ("login.password_failed", "login.otp_failed", "recovery.code_failed")
SUSPICIOUS_TYPES = ("login.suspicious", "login.denied_by_user", "account.otp_lockout",
                    "telegram.link_duplicate_identity", "telegram.callback_identity_mismatch",
                    "login.otp_replay_blocked", "login.otp_cross_transaction", "telegram.webhook_rejected")


class ReasonIn(BaseModel):
    reason: str = Field(min_length=10, max_length=300)


class SettingsIn(BaseModel):
    changes: dict[str, int]


def _demo_filter(include_demo: bool):
    return True if include_demo else AuditEvent.is_demo.is_(False)


def _count_events(db: DbSession, types: tuple[str, ...], since, include_demo: bool) -> int:
    return db.scalar(select(func.count()).select_from(AuditEvent).where(
        AuditEvent.event_type.in_(types), AuditEvent.created_at >= since, _demo_filter(include_demo))) or 0


@router.get("/overview")
def overview(auth: Auth = Depends(admin_session), db: DbSession = Depends(get_db),
             days: int = Query(14, ge=1, le=90), include_demo: bool = True):
    now = utcnow()
    since = now - timedelta(days=days)
    user_filter = True if include_demo else User.is_demo.is_(False)
    total_users = db.scalar(select(func.count()).select_from(User).where(user_filter)) or 0
    linked = db.scalar(select(func.count()).select_from(TelegramIdentity).join(User).where(user_filter)) or 0
    active_sessions = db.scalar(select(func.count()).select_from(Session).where(
        Session.revoked_at.is_(None), Session.expires_at > now,
        Session.last_seen_at > now - timedelta(minutes=get_settings().session_idle_minutes))) or 0
    expired_challenges = db.scalar(select(func.count()).select_from(OtpChallenge).where(
        OtpChallenge.created_at >= since,
        or_(OtpChallenge.status == "expired",
            and_(OtpChallenge.status == "pending", OtpChallenge.expires_at <= now)))) or 0
    delivery_failures = db.scalar(select(func.count()).select_from(TelegramDelivery).where(
        TelegramDelivery.created_at >= since, TelegramDelivery.status.in_(("failed", "blocked")))) or 0

    day = func.date(AuditEvent.created_at)  # portable: SQLite returns str, PostgreSQL date
    rows = db.execute(select(day, AuditEvent.event_type, func.count()).where(
        AuditEvent.created_at >= since, _demo_filter(include_demo),
        AuditEvent.event_type.in_(("login.success",) + FAILED_AUTH_TYPES + SUSPICIOUS_TYPES))
        .group_by(day, AuditEvent.event_type)).all()
    series: dict[str, dict[str, int]] = {}
    for i in range(days):
        d = (since + timedelta(days=i + 1)).date().isoformat()
        series[d] = {"success": 0, "failure": 0, "suspicious": 0}
    for d, et, c in rows:
        key = d.isoformat() if hasattr(d, "isoformat") else str(d)
        if key not in series:
            continue
        bucket = "success" if et == "login.success" else "failure" if et in FAILED_AUTH_TYPES else "suspicious"
        series[key][bucket] += c

    recent = db.scalars(select(AuditEvent).where(AuditEvent.severity.in_(("warning", "critical")),
                                                 _demo_filter(include_demo))
                        .order_by(AuditEvent.created_at.desc()).limit(8)).all()
    has_demo = (db.scalar(select(func.count()).select_from(AuditEvent).where(AuditEvent.is_demo.is_(True))) or 0) > 0
    return {
        "window_days": days,
        "has_demo_data": has_demo,
        "metrics": {
            "total_users": total_users,
            "linked_telegram": linked,
            "successful_auth": _count_events(db, ("login.success",), since, include_demo),
            "failed_auth": _count_events(db, FAILED_AUTH_TYPES, since, include_demo),
            "expired_challenges": expired_challenges,
            "suspicious": _count_events(db, SUSPICIOUS_TYPES, since, include_demo),
            "delivery_failures": delivery_failures,
            "otp_resends": _count_events(db, ("login.challenge_resent",), since, include_demo),
            "active_sessions": active_sessions,
        },
        "series": [{"date": k, **v} for k, v in series.items()],
        "recent_events": [_admin_event(db, e) for e in recent],
    }


def _admin_event(db: DbSession, e: AuditEvent) -> dict:
    out = event_out(e)
    out["user_agent"] = e.user_agent
    out["request_id"] = e.request_id
    for key, uid in (("subject", e.subject_user_id), ("actor", e.actor_user_id)):
        u = db.get(User, uid) if uid else None
        out[key] = {"id": u.public_id, "username": u.username} if u else None
    return out


@router.get("/events")
def events(auth: Auth = Depends(admin_session), db: DbSession = Depends(get_db),
           q: str | None = Query(None, max_length=100), severity: str | None = Query(None, pattern="^(info|warning|critical)$"),
           outcome: str | None = Query(None, pattern="^(success|failure)$"),
           event_type: str | None = Query(None, max_length=64), user: str | None = Query(None, max_length=36),
           page: int = Query(1, ge=1, le=10_000), page_size: int = Query(25, ge=5, le=100),
           include_demo: bool = True):
    stmt = select(AuditEvent).where(_demo_filter(include_demo))
    if severity:
        stmt = stmt.where(AuditEvent.severity == severity)
    if outcome:
        stmt = stmt.where(AuditEvent.outcome == outcome)
    if event_type:
        stmt = stmt.where(AuditEvent.event_type.startswith(event_type))
    if user:
        u = db.scalar(select(User).where(User.public_id == user))
        stmt = stmt.where(or_(AuditEvent.subject_user_id == (u.id if u else -1), AuditEvent.actor_user_id == (u.id if u else -1)))
    if q:
        like = f"%{q.lower()}%"
        matching_users = select(User.id).where(or_(User.username.like(like), User.email.like(like)))
        stmt = stmt.where(or_(func.lower(AuditEvent.event_type).like(like), AuditEvent.ip.like(like),
                              func.lower(AuditEvent.details).like(like),
                              AuditEvent.subject_user_id.in_(matching_users)))
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = db.scalars(stmt.order_by(AuditEvent.created_at.desc(), AuditEvent.id.desc())
                      .offset((page - 1) * page_size).limit(page_size)).all()
    types = db.scalars(select(AuditEvent.event_type).distinct().order_by(AuditEvent.event_type)).all()
    return {"events": [_admin_event(db, e) for e in rows], "total": total, "page": page,
            "page_size": page_size, "event_types": types}


def _user_row(db: DbSession, u: User) -> dict:
    now = utcnow()
    active = db.scalar(select(func.count()).select_from(Session).where(
        Session.user_id == u.id, Session.revoked_at.is_(None), Session.expires_at > now,
        Session.last_seen_at > now - timedelta(minutes=get_settings().session_idle_minutes))) or 0
    t = u.telegram
    return {"id": u.public_id, "username": u.username, "email": u.email, "display_name": u.display_name,
            "role": u.role, "is_active": u.is_active, "is_demo": u.is_demo, "mfa_enabled": u.mfa_enabled,
            "created_at": u.created_at.isoformat(),
            "last_login_at": u.last_login_at.isoformat() if u.last_login_at else None,
            "active_sessions": active,
            "telegram": None if t is None else {"display_name": t.display_name, "username": t.username,
                                                "id_hint": mask_telegram_id(t.telegram_user_id),
                                                "delivery_status": t.delivery_status,
                                                "linked_at": t.linked_at.isoformat()}}


@router.get("/users")
def users(auth: Auth = Depends(admin_session), db: DbSession = Depends(get_db),
          q: str | None = Query(None, max_length=100), status: str | None = Query(None, pattern="^(active|disabled|unlinked)$"),
          page: int = Query(1, ge=1), page_size: int = Query(25, ge=5, le=100)):
    stmt = select(User)
    if q:
        like = f"%{q.lower()}%"
        stmt = stmt.where(or_(User.username.like(like), User.email.like(like), func.lower(User.display_name).like(like)))
    if status == "active":
        stmt = stmt.where(User.is_active.is_(True))
    elif status == "disabled":
        stmt = stmt.where(User.is_active.is_(False))
    elif status == "unlinked":
        stmt = stmt.where(User.mfa_enabled.is_(False))
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = db.scalars(stmt.order_by(User.created_at.desc()).offset((page - 1) * page_size).limit(page_size)).all()
    return {"users": [_user_row(db, u) for u in rows], "total": total, "page": page, "page_size": page_size}


def _get_user(db: DbSession, user_id: str) -> User:
    u = db.scalar(select(User).where(User.public_id == user_id))
    if u is None:
        raise ApiError(404, "not_found", "User not found.")
    return u


@router.get("/users/{user_id}")
def user_detail(user_id: str, auth: Auth = Depends(admin_session), db: DbSession = Depends(get_db)):
    u = _get_user(db, user_id)
    active = db.scalars(sessions.active_sessions_query(u.id).order_by(Session.last_seen_at.desc())).all()
    evs = db.scalars(select(AuditEvent).where(or_(AuditEvent.subject_user_id == u.id, AuditEvent.actor_user_id == u.id))
                     .order_by(AuditEvent.created_at.desc()).limit(50)).all()
    devices = db.scalars(select(KnownDevice).where(KnownDevice.user_id == u.id)).all()
    pending_tx = db.scalar(select(func.count()).select_from(LoginTransaction).where(
        LoginTransaction.user_id == u.id, LoginTransaction.status == "pending",
        LoginTransaction.expires_at > utcnow())) or 0
    return {**_user_row(db, u),
            "disabled_reason": u.disabled_reason,
            "recovery_codes_remaining": recovery.remaining(db, u.id),
            "pending_transactions": pending_tx,
            "sessions": [session_out(s, -1) for s in active],
            "devices": [{"id": d.public_id, "label": d.label, "last_ip": d.last_ip,
                         "last_seen_at": d.last_seen_at.isoformat()} for d in devices],
            "events": [_admin_event(db, e) for e in evs]}


@router.post("/users/{user_id}/sessions/revoke-all")
def admin_revoke_all(user_id: str, body: ReasonIn, auth: Auth = Depends(admin_session), db: DbSession = Depends(get_db),
                     meta: RequestMeta = Depends(meta_dep), tg: TelegramService = Depends(tg_dep)):
    require_reauth(auth)
    u = _get_user(db, user_id)
    n = sessions.revoke_all(db, u.id, "revoked_by_admin", except_id=auth.session.id if u.id == auth.user.id else None)
    audit(db, "admin.sessions_revoked", severity="warning", actor_id=auth.user.id, subject_id=u.id, meta=meta,
          details={"count": n, "reason": body.reason})
    db.commit()
    notify(db, tg, u, "admin.sessions_revoked", "Sessions signed out by an administrator",
           f"An administrator signed out {n} session(s) on your account.", severity="warning")
    return {"status": "revoked", "count": n}


@router.delete("/sessions/{session_id}")
def admin_revoke_session(session_id: str, auth: Auth = Depends(admin_session), db: DbSession = Depends(get_db),
                         meta: RequestMeta = Depends(meta_dep)):
    require_reauth(auth)
    s = db.scalar(select(Session).where(Session.public_id == session_id))
    if s is None:
        raise ApiError(404, "not_found", "Session not found.")
    if s.id == auth.session.id:
        raise ApiError(400, "current_session", "You cannot revoke your own current session here.")
    sessions.revoke(db, s, "revoked_by_admin")
    audit(db, "admin.session_revoked", severity="warning", actor_id=auth.user.id, subject_id=s.user_id, meta=meta,
          details={"session": s.public_id, "device": s.device_label})
    db.commit()
    return {"status": "revoked"}


@router.post("/users/{user_id}/telegram/unlink")
def admin_unlink(user_id: str, body: ReasonIn, auth: Auth = Depends(admin_session), db: DbSession = Depends(get_db),
                 meta: RequestMeta = Depends(meta_dep), tg: TelegramService = Depends(tg_dep)):
    """Administrative unlink (e.g. verified lost-phone case). This does NOT grant
    access: the user must still sign in with their password and then re-enrol a
    Telegram account, and every session is revoked."""
    require_reauth(auth)
    u = _get_user(db, user_id)
    if u.id == auth.user.id:
        raise ApiError(400, "self_action", "Use your own security settings to unlink your Telegram account.")
    ident = u.telegram
    if ident is None:
        raise ApiError(400, "not_linked", "User has no linked Telegram account.")
    notify(db, tg, u, "admin.telegram_unlinked", "Telegram unlinked by an administrator",
           f"An administrator removed Telegram from your account. Reason: {body.reason}", severity="critical",
           chat_id=ident.chat_id)
    db.delete(ident)
    u.mfa_enabled = False
    recovery.clear(db, u.id)
    n = sessions.revoke_all(db, u.id, "admin_unlinked_telegram")
    audit(db, "admin.telegram_unlinked", severity="critical", actor_id=auth.user.id, subject_id=u.id, meta=meta,
          details={"reason": body.reason, "sessions_revoked": n})
    db.commit()
    return {"status": "unlinked", "sessions_revoked": n}


@router.post("/users/{user_id}/disable")
def admin_disable(user_id: str, body: ReasonIn, auth: Auth = Depends(admin_session), db: DbSession = Depends(get_db),
                  meta: RequestMeta = Depends(meta_dep)):
    require_reauth(auth)
    u = _get_user(db, user_id)
    if u.id == auth.user.id:
        raise ApiError(400, "self_action", "You cannot disable your own account.")
    u.is_active, u.disabled_reason = False, body.reason
    n = sessions.revoke_all(db, u.id, "account_disabled")
    audit(db, "admin.user_disabled", severity="critical", actor_id=auth.user.id, subject_id=u.id, meta=meta,
          details={"reason": body.reason, "sessions_revoked": n})
    db.commit()
    return {"status": "disabled"}


@router.post("/users/{user_id}/enable")
def admin_enable(user_id: str, body: ReasonIn, auth: Auth = Depends(admin_session), db: DbSession = Depends(get_db),
                 meta: RequestMeta = Depends(meta_dep)):
    require_reauth(auth)
    u = _get_user(db, user_id)
    u.is_active, u.disabled_reason = True, None
    audit(db, "admin.user_enabled", severity="warning", actor_id=auth.user.id, subject_id=u.id, meta=meta,
          details={"reason": body.reason})
    db.commit()
    return {"status": "enabled"}


@router.get("/settings")
def get_settings_view(auth: Auth = Depends(admin_session), db: DbSession = Depends(get_db)):
    s = get_settings()
    bounds = {}
    for k, f in SecurityPolicy.model_fields.items():
        lo = next((m.ge for m in f.metadata if hasattr(m, "ge")), None)
        hi = next((m.le for m in f.metadata if hasattr(m, "le")), None)
        bounds[k] = {"min": lo, "max": hi}
    return {
        "policy": get_policy(db).model_dump(), "bounds": bounds, "editable": list(EDITABLE_KEYS),
        "static": {
            "environment": s.environment, "telegram_mode": s.telegram_mode, "require_mfa": s.require_mfa,
            "otp_digits": s.otp_digits, "session_idle_minutes": s.session_idle_minutes,
            "session_absolute_hours": s.session_absolute_hours, "reauth_window_minutes": s.reauth_window_minutes,
            "cookie_secure": s.cookie_secure, "trust_proxy_headers": s.trust_proxy_headers,
            "password_hashing": f"Argon2id (t={s.argon2_time_cost}, m={s.argon2_memory_kib} KiB, p={s.argon2_parallelism})",
            "bot_token_configured": s.telegram_bot_token is not None,
            "webhook_secret_configured": s.telegram_webhook_secret is not None,
        },
    }


@router.put("/settings")
def put_settings(body: SettingsIn, auth: Auth = Depends(admin_session), db: DbSession = Depends(get_db),
                 meta: RequestMeta = Depends(meta_dep)):
    require_reauth(auth)
    unknown = set(body.changes) - set(EDITABLE_KEYS)
    if unknown:
        raise ApiError(422, "validation_error", f"Unknown setting(s): {', '.join(sorted(unknown))}")
    try:
        policy, diff = update_policy(db, body.changes, auth.user.id)
    except ValidationError as exc:
        fields = {str(e["loc"][0]): e["msg"] for e in exc.errors()}
        raise ApiError(422, "validation_error", "One or more values are out of the allowed range.", fields=fields) from None
    audit(db, "admin.settings_changed", severity="warning", actor_id=auth.user.id, meta=meta,
          details={"changes": json.dumps(diff)})
    db.commit()
    return {"policy": policy.model_dump(), "changed": list(diff)}


@router.get("/health")
def health(auth: Auth = Depends(admin_session), db: DbSession = Depends(get_db), tg: TelegramService = Depends(tg_dep),
           refresh: bool = False):
    t0 = time.perf_counter()
    db_ok = True
    try:
        db.execute(text("SELECT 1"))
    except Exception:
        db_ok = False
    db_ms = round((time.perf_counter() - t0) * 1000, 1)
    h = tg.health(force=refresh)
    since = utcnow() - timedelta(hours=24)
    by_status = dict(db.execute(select(TelegramDelivery.status, func.count()).where(
        TelegramDelivery.created_at >= since).group_by(TelegramDelivery.status)).all())
    webhook = None
    if tg.mode == "webhook":
        try:
            info = tg.call("getWebhookInfo", {}, 5.0) or {}
            webhook = {"url_set": bool(info.get("url")), "pending_update_count": info.get("pending_update_count"),
                       "last_error_message": info.get("last_error_message")}
        except Exception as exc:  # noqa: BLE001 - surfaced to admin as text
            webhook = {"error": str(exc)}
    blocked = db.scalar(select(func.count()).select_from(TelegramIdentity).where(
        TelegramIdentity.delivery_status != "ok")) or 0
    s = get_settings()
    return {
        "database": {"ok": db_ok, "latency_ms": db_ms, "dialect": db.bind.dialect.name if db.bind else "unknown"},
        "telegram": {"mode": tg.mode, "ok": h.ok, "detail": h.detail, "bot_username": h.bot_username or tg.bot_username,
                     "webhook": webhook, "poller": tg.poller_status, "identities_with_delivery_problems": blocked,
                     "dev_outbox": s.is_dev_outbox},
        "deliveries_24h": {"sent": by_status.get("sent", 0), "failed": by_status.get("failed", 0),
                           "blocked": by_status.get("blocked", 0), "pending": by_status.get("pending", 0)},
        "environment": s.environment,
        "version": "0.1.0",
    }


_ = TelegramIdentity
