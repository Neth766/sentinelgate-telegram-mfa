from __future__ import annotations

from datetime import timedelta

from sqlalchemy import update

from app.db import utcnow
from app.models import Session


def test_csrf_token_required(client):
    del client.headers["X-CSRF-Token"]
    r = client.post("/api/auth/login", json={"identifier": "a", "password": "b"})
    assert r.status_code == 403 and r.json()["error"]["code"] == "csrf_failed"


def test_forged_csrf_token_rejected(client):
    client.headers["X-CSRF-Token"] = "forged.0000"
    client.cookies.set("sg_csrf", "forged.0000")
    r = client.post("/api/auth/login", json={"identifier": "a", "password": "b"})
    assert r.status_code == 403


def test_cross_origin_rejected(client):
    r = client.post("/api/auth/login", json={"identifier": "a", "password": "b"},
                    headers={"Origin": "https://evil.example"})
    assert r.status_code == 403 and r.json()["error"]["code"] == "origin_not_allowed"


def test_security_headers(client):
    r = client.get("/api/health")
    assert r.headers["X-Content-Type-Options"] == "nosniff"
    assert r.headers["X-Frame-Options"] == "DENY"
    assert r.headers["Cache-Control"] == "no-store"
    assert "default-src 'none'" in r.headers["Content-Security-Policy"]


def test_session_cookie_flags(h, client):
    r = client.post("/api/auth/register", json={"username": "alice", "email": "a@example.test",
                                                "password": "correct horse battery staple"})
    cookie = [v for k, v in r.headers.multi_items() if k == "set-cookie" and v.startswith("sg_session")][0]
    assert "HttpOnly" in cookie and "SameSite=lax" in cookie and "Path=/" in cookie


def test_logout_revokes_server_side(h, client, database):
    info = h.enrolled_user("alice")
    h.full_login("alice", info["tg_id"])
    token = [c.value for c in client.cookies.jar if c.name == "sg_session"][0]
    client.post("/api/auth/logout")
    from app.services import sessions

    assert sessions.resolve(database.session(), token) is None
    client.cookies.set("sg_session", token)
    assert client.get("/api/auth/me").status_code == 401


def test_idle_timeout(h, client, database):
    info = h.enrolled_user("alice")
    h.full_login("alice", info["tg_id"])
    db = database.session()
    db.execute(update(Session).values(last_seen_at=utcnow() - timedelta(hours=2)))
    db.commit()
    assert client.get("/api/auth/me").status_code == 401


def test_absolute_timeout(h, client, database):
    info = h.enrolled_user("alice")
    h.full_login("alice", info["tg_id"])
    db = database.session()
    db.execute(update(Session).values(expires_at=utcnow() - timedelta(seconds=1)))
    db.commit()
    assert client.get("/api/auth/me").status_code == 401


def test_list_and_revoke_other_sessions(h, make_client):
    info = h.enrolled_user("alice")
    a, b = make_client(), make_client()
    h.full_login("alice", info["tg_id"], a)
    h.full_login("alice", info["tg_id"], b)
    sessions_a = a.get("/api/account/sessions").json()["sessions"]
    assert len(sessions_a) == 2
    other = [s for s in sessions_a if not s["current"]][0]
    assert a.delete(f"/api/account/sessions/{other['id']}").status_code == 200
    assert b.get("/api/auth/me").status_code == 401
    assert a.get("/api/auth/me").status_code == 200


def test_cannot_revoke_other_users_session(h, make_client):
    ia = h.enrolled_user("alice")
    ib = h.enrolled_user("bob")
    a, b = make_client(), make_client()
    h.full_login("alice", ia["tg_id"], a)
    h.full_login("bob", ib["tg_id"], b)
    bob_session = b.get("/api/account/sessions").json()["sessions"][0]["id"]
    assert a.delete(f"/api/account/sessions/{bob_session}").status_code == 404
    assert b.get("/api/auth/me").status_code == 200


def test_password_change_revokes_other_sessions_and_rotates(h, make_client, fake_tg):
    info = h.enrolled_user("alice")
    a, b = make_client(), make_client()
    h.full_login("alice", info["tg_id"], a)
    h.full_login("alice", info["tg_id"], b)
    r = a.post("/api/auth/password/change", json={"current_password": "correct horse battery staple",
                                                   "new_password": "another long passphrase 42"})
    assert r.status_code == 200 and r.json()["sessions_revoked"] == 1
    assert b.get("/api/auth/me").status_code == 401
    assert a.get("/api/auth/me").status_code == 200
    assert "Password changed" in fake_tg.messages_to(info["tg_id"])[-1]["text"]


def test_reauth_wrong_password(h, client):
    h.register("alice")
    r = client.post("/api/auth/reauth", json={"password": "wrong wrong wrong"})
    assert r.status_code == 400
