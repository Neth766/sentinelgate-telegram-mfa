from __future__ import annotations

import hmac
import json

from fastapi import APIRouter, Depends, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session as DbSession

from app.api.deps import Auth, any_session, full_session, meta_dep, require_reauth, tg_dep
from app.config import get_settings
from app.db import get_db
from app.errors import ApiError
from app.security.request_context import RequestMeta
from app.services import linking, recovery, sessions
from app.services.audit import audit
from app.services.notifications import notify
from app.services.policy import get_policy
from app.telegram import templates
from app.telegram.service import TelegramService
from app.telegram.updates import InvalidUpdate, parse_update, process_update

router = APIRouter(prefix="/api/telegram", tags=["telegram"])


class ConfirmIn(BaseModel):
    code: str = Field(min_length=1, max_length=12)


@router.post("/link/start")
def link_start(auth: Auth = Depends(any_session), db: DbSession = Depends(get_db),
               meta: RequestMeta = Depends(meta_dep), tg: TelegramService = Depends(tg_dep)):
    if auth.is_full and auth.user.telegram is None:
        # Linking into an already-authenticated (e.g. password-only) account needs fresh proof.
        require_reauth(auth)
    req, token = linking.start_link(db, auth.user, auth.session, get_policy(db))
    audit(db, "telegram.link_started", subject_id=auth.user.id, actor_id=auth.user.id, meta=meta,
          details={"link": req.public_id}, commit=True)
    return {**linking.link_status_payload(req), "deep_link": tg.deep_link(token),
            "bot_username": tg.bot_username, "start_parameter": token,
            "mode": tg.mode}


@router.get("/link/{link_id}")
def link_status(link_id: str, auth: Auth = Depends(any_session), db: DbSession = Depends(get_db)):
    return linking.link_status_payload(linking.get_owned(db, auth.user, auth.session, link_id))


@router.post("/link/{link_id}/confirm")
def link_confirm(link_id: str, body: ConfirmIn, response: Response, auth: Auth = Depends(any_session),
                 db: DbSession = Depends(get_db), meta: RequestMeta = Depends(meta_dep),
                 tg: TelegramService = Depends(tg_dep)):
    from app.services import ratelimit

    lim = ratelimit.hit(db, f"link:confirm:{auth.user.id}", 20, 3600)
    if not lim.allowed:
        raise ApiError(429, "rate_limited", "Too many attempts. Try again later.", retry_after=lim.retry_after)
    ident = linking.confirm(db, auth.user, auth.session, link_id, body.code.strip())
    user = auth.user
    codes = recovery.generate(db, user)
    # Privilege change -> rotate the session token. Possession of the linked
    # Telegram account has just been proven, so the session becomes full.
    new_level = "telegram" if auth.session.mfa_level in ("enrollment", "password") else auth.session.mfa_level
    new_sess, token = sessions.rotate(db, auth.session, user, new_level, meta, "mfa_upgraded")
    sessions.set_session_cookie(response, token, new_sess)
    sessions.ensure_device_cookie(response, meta)
    revoked = sessions.revoke_all(db, user.id, "mfa_enabled", except_id=new_sess.id)
    audit(db, "telegram.linked", severity="warning", subject_id=user.id, actor_id=user.id, meta=meta,
          details={"telegram_user": linking.mask_telegram_id(ident.telegram_user_id),
                   "other_sessions_revoked": revoked})
    db.commit()
    db.refresh(user)
    notify(db, tg, user, "telegram.linked", "Telegram account linked",
           f"Telegram account {ident.display_name} is now your second factor. "
           "If you did not do this, contact your administrator immediately.", severity="warning")
    return {"status": "linked", "recovery_codes": codes,
            "telegram": {"display_name": ident.display_name, "username": ident.username,
                         "id_hint": linking.mask_telegram_id(ident.telegram_user_id)}}


@router.post("/link/{link_id}/cancel")
def link_cancel(link_id: str, auth: Auth = Depends(any_session), db: DbSession = Depends(get_db)):
    from sqlalchemy import update

    from app.models import TelegramLinkRequest

    req = linking.get_owned(db, auth.user, auth.session, link_id)
    db.execute(update(TelegramLinkRequest).where(TelegramLinkRequest.id == req.id,
                                                 TelegramLinkRequest.status.in_(("pending", "claimed")))
               .values(status="cancelled"))
    db.commit()
    return {"status": "cancelled"}


@router.delete("/link")
def unlink(response: Response, auth: Auth = Depends(full_session), db: DbSession = Depends(get_db),
           meta: RequestMeta = Depends(meta_dep), tg: TelegramService = Depends(tg_dep)):
    require_reauth(auth)
    user = auth.user
    ident = user.telegram
    if ident is None:
        raise ApiError(400, "not_linked", "No Telegram account is linked.")
    old_chat = ident.chat_id
    notify(db, tg, user, "telegram.unlinked", "Telegram account unlinked",
           "Telegram was removed as your second factor. You must link a Telegram account again to sign in.",
           severity="critical", chat_id=old_chat)
    db.delete(ident)
    user.mfa_enabled = False
    recovery.clear(db, user.id)
    revoked = sessions.revoke_all(db, user.id, "mfa_removed", except_id=auth.session.id)
    level = "enrollment" if get_settings().require_mfa else "password"
    new_sess, token = sessions.rotate(db, auth.session, user, level, meta, "mfa_removed")
    sessions.set_session_cookie(response, token, new_sess)
    audit(db, "telegram.unlinked", severity="critical", subject_id=user.id, actor_id=user.id, meta=meta,
          details={"other_sessions_revoked": revoked})
    db.commit()
    return {"status": "unlinked", "session_level": level}


@router.post("/webhook", include_in_schema=False)
async def webhook(request: Request, db: DbSession = Depends(get_db)):
    from app.telegram.service import get_telegram_service

    s = get_settings()
    if s.telegram_mode != "webhook" or s.telegram_webhook_secret is None:
        return JSONResponse({"ok": False}, status_code=404)
    supplied = request.headers.get("x-telegram-bot-api-secret-token", "")
    if not hmac.compare_digest(supplied.encode(), s.telegram_webhook_secret.get_secret_value().encode()):
        audit(db, "telegram.webhook_rejected", severity="warning", outcome="failure",
              details={"reason": "bad_secret"}, commit=True)
        return JSONResponse({"ok": False}, status_code=401)
    declared = request.headers.get("content-length")
    if declared and (not declared.isdigit() or int(declared) > s.webhook_max_body_bytes):
        return JSONResponse({"ok": False, "error": "payload too large"}, status_code=413)
    body = b""
    async for chunk in request.stream():
        body += chunk
        if len(body) > s.webhook_max_body_bytes:
            return JSONResponse({"ok": False, "error": "payload too large"}, status_code=413)
    try:
        raw = json.loads(body)
        upd = parse_update(raw)
    except (ValueError, InvalidUpdate):
        audit(db, "telegram.webhook_malformed", severity="warning", outcome="failure", commit=True)
        return JSONResponse({"ok": False, "error": "malformed update"}, status_code=400)
    from starlette.concurrency import run_in_threadpool

    outcome = await run_in_threadpool(process_update, db, get_telegram_service(), upd, "webhook")
    return {"ok": True, "outcome": outcome}


_ = templates
