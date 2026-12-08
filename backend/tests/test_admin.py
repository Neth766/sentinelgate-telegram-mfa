from __future__ import annotations

from sqlalchemy import select

from app.models import AuditEvent


def _admin(h, client):
    info = h.enrolled_user("root")
    h.make_admin("root")
    h.full_login("root", info["tg_id"], client)
    return info


def test_non_admin_forbidden(h, client):
    info = h.enrolled_user("alice")
    h.full_login("alice", info["tg_id"])
    for path in ("/api/admin/overview", "/api/admin/events", "/api/admin/users", "/api/admin/settings", "/api/admin/health"):
        assert client.get(path).status_code == 403, path


def test_admin_requires_mfa_session(h, client):
    h.register("root")
    h.make_admin("root")
    assert client.get("/api/admin/overview").status_code == 403


def test_overview_and_events(h, client, make_client):
    _admin(h, client)
    other = make_client()
    other.post("/api/auth/login", json={"identifier": "root", "password": "bad password!!"})
    ov = client.get("/api/admin/overview").json()
    assert ov["metrics"]["total_users"] == 1
    assert ov["metrics"]["linked_telegram"] == 1
    assert ov["metrics"]["failed_auth"] >= 1
    assert ov["metrics"]["successful_auth"] >= 1
    assert len(ov["series"]) == 14
    ev = client.get("/api/admin/events", params={"severity": "warning", "q": "password_failed"}).json()
    assert ev["total"] >= 1 and all(e["severity"] == "warning" for e in ev["events"])


def test_audit_records_contain_no_secrets(h, client, fake_tg):
    info = _admin(h, client)
    code = fake_tg.last_code(info["tg_id"])
    ev = client.get("/api/admin/events", params={"page_size": 100}).text
    assert code not in ev and "AAtestTOKEN" not in ev and "correct horse" not in ev


def test_admin_unlink_requires_reauth_reason_and_audits(h, client, make_client, database):
    from datetime import timedelta

    from sqlalchemy import update

    from app.db import utcnow
    from app.models import Session

    _admin(h, client)
    victim = make_client()
    vinfo = h.enrolled_user("alice", victim)
    h.full_login("alice", vinfo["tg_id"], victim)
    uid = [u for u in client.get("/api/admin/users").json()["users"] if u["username"] == "alice"][0]["id"]
    db = database.session()
    db.execute(update(Session).values(reauth_at=utcnow() - timedelta(hours=1)))
    db.commit()
    assert client.post(f"/api/admin/users/{uid}/telegram/unlink", json={"reason": "lost phone verified"}).status_code == 403
    h.reauth()
    assert client.post(f"/api/admin/users/{uid}/telegram/unlink", json={"reason": "short"}).status_code == 422
    r = client.post(f"/api/admin/users/{uid}/telegram/unlink", json={"reason": "lost phone verified by ticket 42"})
    assert r.status_code == 200
    assert victim.get("/api/auth/me").status_code == 401
    ev = database.session().scalar(select(AuditEvent).where(AuditEvent.event_type == "admin.telegram_unlinked"))
    assert ev is not None and ev.severity == "critical" and ev.actor_user_id != ev.subject_user_id
    # The unlinked user is NOT logged in by this: they still need their password and must re-enrol.
    r = h.begin_login("alice", victim)
    assert r.json()["status"] == "enrollment_required"


def test_admin_disable_user(h, client, make_client):
    _admin(h, client)
    h.enrolled_user("alice", make_client())
    h.reauth()
    uid = [u for u in client.get("/api/admin/users").json()["users"] if u["username"] == "alice"][0]["id"]
    assert client.post(f"/api/admin/users/{uid}/disable", json={"reason": "compromised account"}).status_code == 200
    assert h.begin_login("alice", make_client()).status_code == 403
    me = client.get("/api/auth/me").json()["user"]["id"]
    assert client.post(f"/api/admin/users/{me}/disable", json={"reason": "self disable attempt"}).status_code == 400


def test_settings_bounds(h, client):
    _admin(h, client)
    h.reauth()
    r = client.put("/api/admin/settings", json={"changes": {"otp_max_attempts": 1000}})
    assert r.status_code == 422
    r = client.put("/api/admin/settings", json={"changes": {"otp_max_attempts": 3}})
    assert r.status_code == 200 and r.json()["policy"]["otp_max_attempts"] == 3
    assert client.put("/api/admin/settings", json={"changes": {"bogus": 1}}).status_code == 422


def test_health(h, client):
    _admin(h, client)
    r = client.get("/api/admin/health").json()
    assert r["database"]["ok"] and r["telegram"]["ok"]
    assert "token" not in str(r).lower() or "AAtest" not in str(r)
