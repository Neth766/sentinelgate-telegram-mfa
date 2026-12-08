from __future__ import annotations

from sqlalchemy import func, select

from app.models import ProcessedUpdate


def test_invalid_webhook_secret_rejected(h):
    r = h.webhook(h.start_update(1, "/start"), secret="wrong-secret-wrong-secret")
    assert r.status_code == 401


def test_missing_webhook_secret_rejected(client, h):
    r = client.post("/api/telegram/webhook", json=h.start_update(1, "/start"))
    assert r.status_code == 401


def test_malformed_json(client):
    r = client.post("/api/telegram/webhook", content=b"{not json",
                    headers={"X-Telegram-Bot-Api-Secret-Token": "webhook-secret-for-tests-0123456789",
                             "Content-Type": "application/json"})
    assert r.status_code == 400


def test_malformed_update_structure(h):
    for bad in ({"update_id": "x"}, {"message": {}}, [], {"update_id": -1},
                {"update_id": 5, "message": {"message_id": 1, "date": 1, "chat": {"id": 1}}}):
        r = h.webhook(bad)
        assert r.status_code == 400, bad


def test_oversized_payload_rejected(h):
    big = h.start_update(1, "/start")
    big["message"]["padding"] = "x" * 70_000
    assert h.webhook(big).status_code == 413


def test_duplicate_update_processed_once(h, fake_tg, database):
    upd = h.start_update(31337, "/start")
    assert h.webhook(upd).json()["outcome"] == "welcome"
    assert h.webhook(upd).json()["outcome"] == "duplicate"
    assert len(fake_tg.messages_to(31337)) == 1
    assert database.session().scalar(select(func.count()).select_from(ProcessedUpdate)) == 1


def test_webhook_disabled_outside_webhook_mode(h, settings):
    object.__setattr__(settings, "telegram_mode", "polling")
    assert h.webhook(h.start_update(1, "/start")).status_code == 404


def test_webhook_exempt_from_csrf_but_api_is_not(client, h):
    del client.headers["X-CSRF-Token"]
    assert h.webhook(h.start_update(2, "/start")).status_code == 200
    assert client.post("/api/auth/login", json={"identifier": "a", "password": "b"}).status_code == 403
