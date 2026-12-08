from __future__ import annotations

import json

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session as DbSession

from app.api.deps import Auth, full_session, meta_dep, require_reauth, tg_dep
from app.db import get_db, utcnow
from app.errors import ApiError
from app.models import AuditEvent, KnownDevice, Notification, RecoveryCode, Session
from app.security.request_context import RequestMeta
from app.services import recovery, sessions
from app.services.audit import audit
from app.services.linking import mask_telegram_id
from app.services.notifications import notify
from app.telegram.service import TelegramService

router = APIRouter(prefix="/api/account", tags=["account"])

# Events a user sees in their own activity log (admin-only internals excluded).
USER_VISIBLE_PREFIXES = ("login.", "session.", "account.", "telegram.", "recovery.", "admin.")


def session_out(s: Session, current_id: int) -> dict:
    return {
        "id": s.public_id, "device": s.device_label or "Unknown device", "ip": s.ip,
        "created_at": s.created_at.isoformat(), "last_seen_at": s.last_seen_at.isoformat(),
        "expires_at": s.expires_at.isoformat(), "mfa_level": s.mfa_level, "current": s.id == current_id,
    }


def event_out(e: AuditEvent) -> dict:
    return {"id": e.public_id, "type": e.event_type, "severity": e.severity, "outcome": e.outcome,
            "created_at": e.created_at.isoformat(), "ip": e.ip, "details": json.loads(e.details or "{}"),
            "is_demo": e.is_demo}


@router.get("/overview")
def overview(auth: Auth = Depends(full_session), db: DbSession = Depends(get_db)):
    u = auth.user
    active = db.scalars(sessions.active_sessions_query(u.id)).all()
    rc_total = db.scalar(select(func.count()).select_from(RecoveryCode).where(RecoveryCode.user_id == u.id)) or 0
    rc_left = recovery.remaining(db, u.id)
    devices = db.scalar(select(func.count()).select_from(KnownDevice).where(KnownDevice.user_id == u.id)) or 0
    unread = db.scalar(select(func.count()).select_from(Notification).where(
        Notification.user_id == u.id, Notification.read_at.is_(None))) or 0
    last_fail = db.scalar(select(AuditEvent).where(
        AuditEvent.subject_user_id == u.id, AuditEvent.outcome == "failure").order_by(AuditEvent.created_at.desc()).limit(1))
    tg = u.telegram
    checks = [
        {"key": "mfa", "ok": u.mfa_enabled, "label": "Two-factor authentication via Telegram"},
        {"key": "recovery", "ok": rc_left >= 3, "label": "Recovery codes available"},
        {"key": "delivery", "ok": bool(tg and tg.delivery_status == "ok"), "label": "Telegram delivery healthy"},
        {"key": "sessions", "ok": len(active) <= 5, "label": "Reasonable number of active sessions"},
    ]
    return {
        "score": round(100 * sum(c["ok"] for c in checks) / len(checks)),
        "checks": checks,
        "telegram": None if tg is None else {
            "display_name": tg.display_name, "username": tg.username, "id_hint": mask_telegram_id(tg.telegram_user_id),
            "linked_at": tg.linked_at.isoformat(), "delivery_status": tg.delivery_status,
            "last_delivery_at": tg.last_delivery_at.isoformat() if tg.last_delivery_at else None,
        },
        "recovery_codes": {"remaining": rc_left, "total": rc_total},
        "active_sessions": len(active),
        "known_devices": devices,
        "unread_notifications": unread,
        "password_changed_at": u.password_changed_at.isoformat(),
        "last_login_at": u.last_login_at.isoformat() if u.last_login_at else None,
        "last_failure": event_out(last_fail) if last_fail else None,
    }


@router.get("/sessions")
def list_sessions(auth: Auth = Depends(full_session), db: DbSession = Depends(get_db)):
    rows = db.scalars(sessions.active_sessions_query(auth.user.id).order_by(Session.last_seen_at.desc())).all()
    return {"sessions": [session_out(s, auth.session.id) for s in rows]}


@router.delete("/sessions/{session_id}")
def revoke_session(session_id: str, auth: Auth = Depends(full_session), db: DbSession = Depends(get_db),
                   meta: RequestMeta = Depends(meta_dep)):
    s = db.scalar(select(Session).where(Session.public_id == session_id, Session.user_id == auth.user.id))
    if s is None:
        raise ApiError(404, "not_found", "Session not found.")
    if s.id == auth.session.id:
        raise ApiError(400, "current_session", "Use sign out to end the current session.")
    sessions.revoke(db, s, "revoked_by_user")
    audit(db, "session.revoked", subject_id=auth.user.id, actor_id=auth.user.id, meta=meta,
          details={"session": s.public_id, "device": s.device_label})
    db.commit()
    return {"status": "revoked"}


@router.post("/sessions/revoke-others")
def revoke_others(auth: Auth = Depends(full_session), db: DbSession = Depends(get_db),
                  meta: RequestMeta = Depends(meta_dep)):
    n = sessions.revoke_all(db, auth.user.id, "revoked_by_user", except_id=auth.session.id)
    audit(db, "session.revoked_all_others", subject_id=auth.user.id, actor_id=auth.user.id, meta=meta,
          details={"count": n})
    db.commit()
    return {"status": "revoked", "count": n}


@router.get("/devices")
def devices(auth: Auth = Depends(full_session), db: DbSession = Depends(get_db)):
    rows = db.scalars(select(KnownDevice).where(KnownDevice.user_id == auth.user.id)
                      .order_by(KnownDevice.last_seen_at.desc())).all()
    current = auth.session.device_hash
    return {"devices": [{"id": d.public_id, "label": d.label, "first_seen_at": d.first_seen_at.isoformat(),
                         "last_seen_at": d.last_seen_at.isoformat(), "last_ip": d.last_ip,
                         "current": d.device_hash == current} for d in rows]}


@router.delete("/devices/{device_id}")
def forget_device(device_id: str, auth: Auth = Depends(full_session), db: DbSession = Depends(get_db),
                  meta: RequestMeta = Depends(meta_dep)):
    d = db.scalar(select(KnownDevice).where(KnownDevice.public_id == device_id, KnownDevice.user_id == auth.user.id))
    if d is None:
        raise ApiError(404, "not_found", "Device not found.")
    db.execute(update(Session).where(Session.user_id == auth.user.id, Session.device_hash == d.device_hash,
                                     Session.id != auth.session.id, Session.revoked_at.is_(None))
               .values(revoked_at=utcnow(), revoked_reason="device_forgotten"))
    db.delete(d)
    audit(db, "account.device_forgotten", subject_id=auth.user.id, actor_id=auth.user.id, meta=meta,
          details={"device": d.label})
    db.commit()
    return {"status": "forgotten"}


@router.get("/activity")
def activity(auth: Auth = Depends(full_session), db: DbSession = Depends(get_db),
             page: int = Query(1, ge=1, le=1000), page_size: int = Query(20, ge=5, le=100),
             outcome: str | None = Query(None, pattern="^(success|failure)$")):
    q = select(AuditEvent).where(AuditEvent.subject_user_id == auth.user.id)
    if outcome:
        q = q.where(AuditEvent.outcome == outcome)
    total = db.scalar(select(func.count()).select_from(q.subquery())) or 0
    rows = db.scalars(q.order_by(AuditEvent.created_at.desc()).offset((page - 1) * page_size).limit(page_size)).all()
    return {"events": [event_out(e) for e in rows if e.event_type.startswith(USER_VISIBLE_PREFIXES)],
            "total": total, "page": page, "page_size": page_size}


@router.get("/notifications")
def notifications(auth: Auth = Depends(full_session), db: DbSession = Depends(get_db),
                  unread_only: bool = False, limit: int = Query(50, ge=1, le=200)):
    q = select(Notification).where(Notification.user_id == auth.user.id)
    if unread_only:
        q = q.where(Notification.read_at.is_(None))
    rows = db.scalars(q.order_by(Notification.created_at.desc()).limit(limit)).all()
    unread = db.scalar(select(func.count()).select_from(Notification).where(
        Notification.user_id == auth.user.id, Notification.read_at.is_(None))) or 0
    return {"unread": unread, "notifications": [
        {"id": n.public_id, "kind": n.kind, "severity": n.severity, "title": n.title, "body": n.body,
         "created_at": n.created_at.isoformat(), "read": n.read_at is not None} for n in rows]}


@router.post("/notifications/{notification_id}/read")
def mark_read(notification_id: str, auth: Auth = Depends(full_session), db: DbSession = Depends(get_db)):
    db.execute(update(Notification).where(Notification.public_id == notification_id,
                                          Notification.user_id == auth.user.id, Notification.read_at.is_(None))
               .values(read_at=utcnow()))
    db.commit()
    return {"status": "ok"}


@router.post("/notifications/read-all")
def mark_all_read(auth: Auth = Depends(full_session), db: DbSession = Depends(get_db)):
    db.execute(update(Notification).where(Notification.user_id == auth.user.id, Notification.read_at.is_(None))
               .values(read_at=utcnow()))
    db.commit()
    return {"status": "ok"}


@router.get("/recovery-codes")
def recovery_status(auth: Auth = Depends(full_session), db: DbSession = Depends(get_db)):
    latest = db.scalar(select(RecoveryCode).where(RecoveryCode.user_id == auth.user.id)
                       .order_by(RecoveryCode.created_at.desc()).limit(1))
    total = db.scalar(select(func.count()).select_from(RecoveryCode).where(RecoveryCode.user_id == auth.user.id)) or 0
    return {"remaining": recovery.remaining(db, auth.user.id), "total": total,
            "generated_at": latest.created_at.isoformat() if latest else None}


@router.post("/recovery-codes/regenerate")
def regenerate_codes(auth: Auth = Depends(full_session), db: DbSession = Depends(get_db),
                     meta: RequestMeta = Depends(meta_dep), tg: TelegramService = Depends(tg_dep)):
    require_reauth(auth)
    if not auth.user.mfa_enabled:
        raise ApiError(400, "mfa_not_enabled", "Link Telegram before generating recovery codes.")
    codes = recovery.generate(db, auth.user)
    audit(db, "recovery.codes_regenerated", severity="warning", subject_id=auth.user.id, actor_id=auth.user.id,
          meta=meta)
    db.commit()
    notify(db, tg, auth.user, "recovery.codes_regenerated", "Recovery codes regenerated",
           "New recovery codes were generated. Previous codes no longer work.", severity="warning")
    return {"codes": codes}


@router.post("/test-notification")
def test_notification(auth: Auth = Depends(full_session), db: DbSession = Depends(get_db),
                      tg: TelegramService = Depends(tg_dep)):
    if auth.user.telegram is None:
        raise ApiError(400, "not_linked", "No Telegram account is linked.")
    from app.services import ratelimit

    lim = ratelimit.hit(db, f"testmsg:user:{auth.user.id}", 3, 600)
    if not lim.allowed:
        raise ApiError(429, "rate_limited", "Test messages are limited. Try again later.", retry_after=lim.retry_after)
    n = notify(db, tg, auth.user, "telegram.test", "Test notification",
               "This is a test message. Telegram delivery for your account is working.", telegram=True)
    from app.models import TelegramDelivery

    d = db.scalar(select(TelegramDelivery).where(TelegramDelivery.idempotency_key == f"notify:{n.public_id}"))
    return {"delivery": {"status": d.status if d else "not_sent", "error_class": d.error_class if d else None}}


_ = Response
