from __future__ import annotations

from datetime import timedelta

from sqlalchemy import update

from app.db import utcnow
from app.models import Session

NEW_PW = "fresh secure passphrase 2026"


def _tx(h, username="alice", client=None):
    r = h.begin_login(username, client)
    assert r.status_code == 200
    return r.json()


def test_recovery_code_login_single_use(h, client, fake_tg):
    info = h.enrolled_user("alice")
    code = info["recovery_codes"][0]
    body = _tx(h)
    r = client.post("/api/auth/login/recovery", json={"transaction_id": body["transaction_id"], "recovery_code": code.lower()})
    assert r.status_code == 200 and r.json()["recovery_codes_remaining"] == 9
    assert client.get("/api/auth/me").json()["session"]["mfa_level"] == "recovery_code"
    assert "Recovery code used" in fake_tg.messages_to(info["tg_id"])[-2]["text"]
    client.post("/api/auth/logout")
    body = _tx(h)
    r = client.post("/api/auth/login/recovery", json={"transaction_id": body["transaction_id"], "recovery_code": code})
    assert r.status_code == 400


def test_recovery_attempts_limited(h, client):
    h.enrolled_user("alice")
    body = _tx(h)
    codes = []
    for _ in range(6):
        r = client.post("/api/auth/login/recovery", json={"transaction_id": body["transaction_id"],
                                                          "recovery_code": "AAAAA-BBBBB"})
        codes.append(r.status_code)
    assert codes[:5] == [400] * 5 and codes[5] == 429


def test_recovery_code_requires_password_step(h, make_client):
    info = h.enrolled_user("alice")
    c = make_client()
    r = c.post("/api/auth/login/recovery", json={"transaction_id": "00000000-0000-0000-0000-000000000000",
                                                 "recovery_code": info["recovery_codes"][0]})
    assert r.status_code == 400


def _reset_start(client, identifier="alice"):
    r = client.post("/api/auth/password/reset/start", json={"identifier": identifier})
    assert r.status_code == 200
    return r.json()


def test_password_reset_requires_telegram_and_recovery_code(h, client, fake_tg):
    info = h.enrolled_user("alice")
    s = _reset_start(client)
    otp = fake_tg.last_code(info["tg_id"])
    # Telegram OTP alone (wrong recovery code) is not enough.
    r = client.post("/api/auth/password/reset/complete", json={
        "transaction_id": s["transaction_id"], "challenge_id": s["challenge_id"], "code": otp,
        "recovery_code": "AAAAA-BBBBB", "new_password": NEW_PW})
    assert r.status_code == 400
    # Recovery code alone (wrong OTP) is not enough.
    r = client.post("/api/auth/password/reset/complete", json={
        "transaction_id": s["transaction_id"], "challenge_id": s["challenge_id"], "code": "000000" if otp != "000000" else "111111",
        "recovery_code": info["recovery_codes"][0], "new_password": NEW_PW})
    assert r.status_code == 400
    r = client.post("/api/auth/password/reset/complete", json={
        "transaction_id": s["transaction_id"], "challenge_id": s["challenge_id"], "code": otp,
        "recovery_code": info["recovery_codes"][0], "new_password": NEW_PW})
    assert r.status_code == 200, r.text
    assert h.begin_login("alice", password=NEW_PW).status_code == 200
    assert h.begin_login("alice").status_code == 401


def test_password_reset_revokes_all_sessions(h, make_client, fake_tg):
    info = h.enrolled_user("alice")
    a, b = make_client(), make_client()
    h.full_login("alice", info["tg_id"], a)
    s = _reset_start(b)
    r = b.post("/api/auth/password/reset/complete", json={
        "transaction_id": s["transaction_id"], "challenge_id": s["challenge_id"],
        "code": fake_tg.last_code(info["tg_id"]), "recovery_code": info["recovery_codes"][1], "new_password": NEW_PW})
    assert r.status_code == 200
    assert a.get("/api/auth/me").status_code == 401


def test_password_reset_does_not_reveal_accounts(h, client):
    h.enrolled_user("alice")
    a = _reset_start(client, "alice")
    b = _reset_start(client, "nobody-here")
    assert a.keys() == b.keys() and a["message"] == b["message"]
    r = client.post("/api/auth/password/reset/complete", json={
        "transaction_id": b["transaction_id"], "challenge_id": b["challenge_id"], "code": "123456",
        "recovery_code": "AAAAA-BBBBB", "new_password": NEW_PW})
    assert r.status_code == 400


def test_login_otp_cannot_be_used_for_reset(h, client, fake_tg):
    info = h.enrolled_user("alice")
    body = _tx(h)
    r = client.post("/api/auth/password/reset/complete", json={
        "transaction_id": body["transaction_id"], "challenge_id": body["challenge"]["id"],
        "code": fake_tg.last_code(info["tg_id"]), "recovery_code": info["recovery_codes"][0], "new_password": NEW_PW})
    assert r.status_code == 400 and r.json()["error"]["code"] == "invalid_transaction"


def test_regenerate_codes_requires_reauth(h, client, database):
    info = h.enrolled_user("alice")
    h.full_login("alice", info["tg_id"])
    db = database.session()
    db.execute(update(Session).values(reauth_at=utcnow() - timedelta(hours=1)))
    db.commit()
    assert client.post("/api/account/recovery-codes/regenerate").status_code == 403
    h.reauth()
    r = client.post("/api/account/recovery-codes/regenerate")
    assert r.status_code == 200 and len(r.json()["codes"]) == 10
    client.post("/api/auth/logout")
    body = _tx(h)
    old = client.post("/api/auth/login/recovery", json={"transaction_id": body["transaction_id"],
                                                        "recovery_code": info["recovery_codes"][0]})
    assert old.status_code == 400


def test_lost_telegram_recovery_path(h, client, fake_tg):
    """Recovery code -> unlink lost Telegram -> link a new one."""
    info = h.enrolled_user("alice")
    body = _tx(h)
    client.post("/api/auth/login/recovery", json={"transaction_id": body["transaction_id"],
                                                  "recovery_code": info["recovery_codes"][0]})
    assert client.delete("/api/telegram/link").status_code == 200
    h.link(tg_id=424242)
    client.post("/api/auth/logout")
    h.full_login("alice", 424242)


def test_unauthenticated_cannot_replace_telegram(client, h):
    h.enrolled_user("alice")
    assert client.post("/api/telegram/link/start").status_code == 401
    assert client.delete("/api/telegram/link").status_code == 401
