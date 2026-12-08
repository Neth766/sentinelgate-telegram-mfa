"""Primary + Telegram second-factor login lifecycle."""

from __future__ import annotations

import threading
from datetime import timedelta

from sqlalchemy import select, update

from app.db import utcnow
from app.models import LoginTransaction, OtpChallenge, Session
from tests.fakes import STRONG_PASSWORD


def _start(h, username="alice", client=None):
    r = h.begin_login(username, client)
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "mfa_required"
    return r.json()


def _verify(c, body, code, challenge_id=None):
    return c.post("/api/auth/login/verify", json={"transaction_id": body["transaction_id"],
                                                  "challenge_id": challenge_id or body["challenge"]["id"], "code": code})


def test_successful_login_with_telegram_otp(h, client, fake_tg):
    info = h.enrolled_user("alice")
    body = _start(h)
    # No authenticated session exists between the password step and the OTP step.
    assert client.get("/api/auth/me").status_code == 401
    msg = fake_tg.messages_to(info["tg_id"])[-1]
    for fragment in ("SentinelGate", "Login verification", "Device:", "IP address:", "Expires:", "Never share"):
        assert fragment in msg["text"]
    assert msg["protect_content"] is True
    assert msg["reply_markup"]["inline_keyboard"][0][0]["callback_data"].startswith("deny:")
    r = _verify(client, body, fake_tg.last_code(info["tg_id"]))
    assert r.status_code == 200
    me = client.get("/api/auth/me").json()
    assert me["session"]["mfa_level"] == "telegram"
    # Post-login notification delivered to Telegram (step 10).
    assert "signed in" in fake_tg.messages_to(info["tg_id"])[-1]["text"].lower() or \
        "sign-in" in fake_tg.messages_to(info["tg_id"])[-1]["text"].lower()


def test_unknown_user_and_wrong_password_are_indistinguishable(h, client):
    h.enrolled_user("alice")
    a = client.post("/api/auth/login", json={"identifier": "alice", "password": "wrong password here"})
    b = client.post("/api/auth/login", json={"identifier": "nobody", "password": "wrong password here"})
    assert a.status_code == b.status_code == 401
    assert a.json() == b.json()


def test_wrong_otp_reports_remaining_attempts_and_locks(h, client, fake_tg, database):
    info = h.enrolled_user("alice")
    body = _start(h)
    real = fake_tg.last_code(info["tg_id"])
    wrong = "000000" if real != "000000" else "111111"
    for expected_remaining in (4, 3, 2, 1, 0):
        r = _verify(client, body, wrong)
        assert r.status_code == 400
        assert r.json()["error"]["attempts_remaining"] == expected_remaining
    # Even the correct code is refused once the challenge is locked.
    r = _verify(client, body, real)
    assert r.status_code == 400 and r.json()["error"]["code"] == "challenge_locked"
    assert client.get("/api/auth/me").status_code == 401


def test_otp_expiration(h, client, fake_tg, database):
    info = h.enrolled_user("alice")
    body = _start(h)
    db = database.session()
    db.execute(update(OtpChallenge).values(expires_at=utcnow() - timedelta(seconds=1)))
    db.commit()
    r = _verify(client, body, fake_tg.last_code(info["tg_id"]))
    assert r.status_code == 400 and r.json()["error"]["code"] == "challenge_expired"


def test_transaction_expiration(h, client, fake_tg, database):
    info = h.enrolled_user("alice")
    body = _start(h)
    db = database.session()
    db.execute(update(LoginTransaction).values(expires_at=utcnow() - timedelta(seconds=1)))
    db.commit()
    r = _verify(client, body, fake_tg.last_code(info["tg_id"]))
    assert r.status_code == 400 and r.json()["error"]["code"] == "transaction_expired"


def test_otp_cannot_be_reused(h, client, fake_tg):
    info = h.enrolled_user("alice")
    body = _start(h)
    code = fake_tg.last_code(info["tg_id"])
    assert _verify(client, body, code).status_code == 200
    r = _verify(client, body, code)
    assert r.status_code == 400


def test_otp_from_other_transaction_is_rejected(h, make_client, fake_tg):
    info = h.enrolled_user("alice")
    c1, c2 = make_client(), make_client()
    b1 = _start(h, client=c1)
    code1 = fake_tg.last_code(info["tg_id"])
    # Second login (different browser) cancels tx1 and creates tx2.
    b2 = _start(h, client=c2)
    # Use tx2 with challenge id + code from tx1: rejected (challenge bound to transaction).
    r = _verify(c2, b2, code1, challenge_id=b1["challenge"]["id"])
    assert r.status_code == 400 and r.json()["error"]["code"] == "invalid_challenge"


def test_transaction_bound_to_initiating_browser(h, make_client, fake_tg):
    info = h.enrolled_user("alice")
    victim, attacker = make_client(), make_client()
    body = _start(h, client=victim)
    # The attacker learns tx id, challenge id and even the code, but lacks the pending cookie.
    r = _verify(attacker, body, fake_tg.last_code(info["tg_id"]))
    assert r.status_code == 400 and r.json()["error"]["code"] == "invalid_transaction"
    assert _verify(victim, body, fake_tg.last_code(info["tg_id"])).status_code == 200


def test_concurrent_otp_submissions_only_one_wins(h, client, fake_tg, database):
    info = h.enrolled_user("alice")
    body = _start(h)
    code = fake_tg.last_code(info["tg_id"])
    results: list[int] = []
    barrier = threading.Barrier(6)

    def worker():
        barrier.wait()
        results.append(_verify(client, body, code).status_code)

    threads = [threading.Thread(target=worker) for _ in range(6)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert results.count(200) == 1, results
    db = database.session()
    assert db.scalar(select(OtpChallenge)).status == "consumed"
    assert len(db.scalars(select(Session).where(Session.mfa_level == "telegram", Session.revoked_at.is_(None))).all()) == 1


def test_resend_cooldown_limit_and_supersede(h, client, fake_tg, database, settings):
    info = h.enrolled_user("alice")
    body = _start(h)
    first = fake_tg.last_code(info["tg_id"])
    r = client.post("/api/auth/login/resend", json={"transaction_id": body["transaction_id"]})
    assert r.status_code == 429 and r.headers.get("Retry-After")
    db = database.session()
    for _ in range(3):
        db.execute(update(OtpChallenge).values(created_at=utcnow() - timedelta(minutes=5)))
        db.commit()
        r = client.post("/api/auth/login/resend", json={"transaction_id": body["transaction_id"]})
        assert r.status_code == 200, r.text
    new_body = r.json()
    # Old challenge superseded: old code with old challenge id fails.
    old = _verify(client, body, first)
    assert old.status_code == 400 and old.json()["error"]["code"] == "challenge_superseded"
    db.execute(update(OtpChallenge).values(created_at=utcnow() - timedelta(minutes=5)))
    db.commit()
    r = client.post("/api/auth/login/resend", json={"transaction_id": body["transaction_id"]})
    assert r.status_code == 429 and r.json()["error"]["code"] == "resend_limit"
    ok = client.post("/api/auth/login/verify", json={"transaction_id": body["transaction_id"],
                                                     "challenge_id": new_body["challenge"]["id"],
                                                     "code": fake_tg.last_code(info["tg_id"])})
    assert ok.status_code == 200


def test_progressive_delay_after_password_failures(h, client):
    h.enrolled_user("alice")
    statuses = [client.post("/api/auth/login", json={"identifier": "alice", "password": "nope-nope-nope"}).status_code
                for _ in range(6)]
    assert statuses[:5] == [401] * 5
    assert statuses[5] == 429
    # Throttling applies identically to accounts that do not exist (no enumeration).
    statuses = [client.post("/api/auth/login", json={"identifier": "ghost", "password": "nope-nope-nope"}).status_code
                for _ in range(6)]
    assert statuses[5] == 429


def test_trusted_device_not_locked_out_by_attacker(h, make_client, fake_tg):
    info = h.enrolled_user("alice")
    owner, attacker = make_client(), make_client()
    h.full_login("alice", info["tg_id"], owner)  # owner's device becomes known
    owner.post("/api/auth/logout")
    for _ in range(8):
        attacker.post("/api/auth/login", json={"identifier": "alice", "password": "guess-guess-guess"})
    assert h.begin_login("alice", attacker).status_code == 429
    # Owner on the known device is unaffected (account lockout DoS mitigation).
    assert h.begin_login("alice", owner).status_code == 200


def test_deny_from_telegram_blocks_transaction(h, client, fake_tg):
    info = h.enrolled_user("alice")
    body = _start(h)
    code = fake_tg.last_code(info["tg_id"])
    r = h.webhook(h.callback_update(info["tg_id"], f"deny:{body['challenge']['id']}"))
    assert r.json()["outcome"] == "denied"
    v = _verify(client, body, code)
    assert v.status_code == 400 and v.json()["error"]["code"] == "transaction_denied"


def test_deny_from_other_telegram_user_is_ignored(h, client, fake_tg):
    info = h.enrolled_user("alice")
    body = _start(h)
    r = h.webhook(h.callback_update(999_999, f"deny:{body['challenge']['id']}"))
    assert r.json()["outcome"] == "deny_rejected"
    assert _verify(client, body, fake_tg.last_code(info["tg_id"])).status_code == 200


def test_otp_values_never_persisted_or_logged(h, client, fake_tg, database, caplog):
    import logging

    caplog.set_level(logging.DEBUG)
    info = h.enrolled_user("alice")
    _start(h)
    code = fake_tg.last_code(info["tg_id"])
    db = database.session()
    raw = db.connection().exec_driver_sql("SELECT * FROM otp_challenges").fetchall()
    events = db.connection().exec_driver_sql("SELECT details FROM audit_events").fetchall()
    assert code not in repr(raw) and code not in repr(events)
    assert code not in caplog.text
    assert "AAtestTOKEN" not in caplog.text


def test_session_rotation_prevents_fixation(h, client, fake_tg, database):
    info = h.enrolled_user("alice")
    planted = "A" * 43
    client.cookies.set("sg_session", planted)
    body = _start(h)
    r = _verify(client, body, fake_tg.last_code(info["tg_id"]))
    assert r.status_code == 200
    issued = r.cookies.get("sg_session")
    assert issued and issued != planted
    from app.services import sessions as sess_svc

    db = database.session()
    assert sess_svc.resolve(db, planted) is None
    assert sess_svc.resolve(db, issued) is not None


def test_disabled_account_cannot_login(h, client, database):
    from app.models import User

    h.enrolled_user("alice")
    db = database.session()
    db.execute(update(User).values(is_active=False))
    db.commit()
    r = h.begin_login("alice")
    assert r.status_code == 403
    r = client.post("/api/auth/login", json={"identifier": "alice", "password": STRONG_PASSWORD + "x"})
    assert r.status_code == 401
