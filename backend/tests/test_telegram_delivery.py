from __future__ import annotations

import logging

from sqlalchemy import select

from app.models import AuditEvent, TelegramDelivery, TelegramIdentity
from app.telegram.client import TelegramError, classify
from tests.fakes import BLOCKED, RATE_LIMITED, SERVER_ERROR


def test_transient_failure_retried_then_succeeds(h, fake_tg, database):
    info = h.enrolled_user("alice")
    fake_tg.fail_with(SERVER_ERROR, "timeout")
    r = h.begin_login("alice")
    assert r.json()["challenge"]["delivery"]["status"] == "sent"
    d = database.session().scalars(select(TelegramDelivery).where(TelegramDelivery.kind == "otp:login")).all()[-1]
    assert d.attempts == 3
    assert len(fake_tg.sleeps) == 2
    assert info


def test_api_outage_reports_failure_without_session(h, client, fake_tg, database):
    h.enrolled_user("alice")
    fake_tg.fail_with(SERVER_ERROR, SERVER_ERROR, SERVER_ERROR)
    r = h.begin_login("alice")
    assert r.status_code == 200
    body = r.json()
    assert body["challenge"]["delivery"]["status"] == "failed"
    assert body["recovery_codes_available"] is True
    assert client.get("/api/auth/me").status_code == 401
    db = database.session()
    assert db.scalar(select(AuditEvent).where(AuditEvent.event_type == "telegram.delivery_failed")) is not None
    assert db.scalar(select(TelegramIdentity)).delivery_status == "failing"


def test_blocked_bot_classified_and_not_retried(h, fake_tg, database):
    h.enrolled_user("alice")
    fake_tg.fail_with(BLOCKED)
    r = h.begin_login("alice")
    assert r.json()["challenge"]["delivery"] == {"status": "blocked", "error_class": "blocked"}
    assert fake_tg.sleeps == []
    assert database.session().scalar(select(TelegramIdentity)).delivery_status == "blocked"


def test_rate_limit_honours_retry_after(h, fake_tg):
    h.enrolled_user("alice")
    fake_tg.fail_with(RATE_LIMITED)
    r = h.begin_login("alice")
    assert r.json()["challenge"]["delivery"]["status"] == "sent"
    assert fake_tg.sleeps == [2.0]


def test_delivery_idempotency(tg_service, database, fake_tg):
    db = database.session()
    a = tg_service.send(db, chat_id=1, kind="t", text="hi", idempotency_key="same")
    b = tg_service.send(db, chat_id=1, kind="t", text="hi", idempotency_key="same")
    assert a.id == b.id and len(fake_tg.messages_to(1)) == 1


def test_bot_token_never_in_errors_or_logs(tg_service, database, fake_tg, caplog):
    caplog.set_level(logging.DEBUG)
    fake_tg.fail_with((401, {"ok": False, "error_code": 401, "description": "Unauthorized"}))
    d = tg_service.send(database.session(), chat_id=1, kind="t", text="x", idempotency_key="k")
    assert d.status == "failed" and d.error_class == "unauthorized"
    assert "AAtestTOKEN" not in caplog.text
    assert "AAtestTOKEN" not in repr(tg_service.transport)
    err = TelegramError("transient", "GET https://api.telegram.org/bot123456789:AAtestTOKENtestTOKENtestTOKENtest123/x")
    assert "AAtestTOKEN" not in str(err)


def test_error_classification():
    assert classify(403, "Forbidden: bot was blocked by the user", None).kind == "blocked"
    assert classify(400, "Bad Request: chat not found", None).kind == "blocked"
    assert classify(429, "Too Many Requests", {"retry_after": 7}).retry_after == 7
    assert classify(500, "x", None).kind == "transient"
    assert classify(401, "Unauthorized", None).kind == "unauthorized"
    assert classify(400, "Bad Request: message is too long", None).kind == "invalid_request"


def test_resend_works_after_failed_delivery(h, client, fake_tg, database):
    from datetime import timedelta

    from sqlalchemy import update

    from app.db import utcnow
    from app.models import OtpChallenge

    info = h.enrolled_user("alice")
    fake_tg.fail_with(SERVER_ERROR, SERVER_ERROR, SERVER_ERROR)
    body = h.begin_login("alice").json()
    db = database.session()
    db.execute(update(OtpChallenge).values(created_at=utcnow() - timedelta(minutes=1)))
    db.commit()
    r = client.post("/api/auth/login/resend", json={"transaction_id": body["transaction_id"]})
    assert r.json()["challenge"]["delivery"]["status"] == "sent"
    v = client.post("/api/auth/login/verify", json={"transaction_id": body["transaction_id"],
                                                    "challenge_id": r.json()["challenge"]["id"],
                                                    "code": fake_tg.last_code(info["tg_id"])})
    assert v.status_code == 200
