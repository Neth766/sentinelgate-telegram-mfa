from __future__ import annotations

from tests.fakes import STRONG_PASSWORD


def test_successful_registration_creates_enrollment_session(client):
    r = client.post("/api/auth/register", json={"username": "Alice", "email": "Alice@Example.test",
                                                "password": STRONG_PASSWORD})
    assert r.status_code == 201
    body = r.json()
    assert body["status"] == "enrollment_required"
    assert body["user"]["username"] == "alice" and body["user"]["email"] == "alice@example.test"
    # Enrollment session is restricted until Telegram is linked.
    assert client.get("/api/auth/me").json()["session"]["mfa_level"] == "enrollment"
    assert client.get("/api/account/overview").status_code == 403


def test_password_policy(client):
    for pw, msg in [("short", "at least"), ("password1234", "too common"), ("aaaaaaaaaaaaaa", "too common"),
                    ("my-alice-password-x", "username")]:
        r = client.post("/api/auth/register", json={"username": "alice", "email": "a@example.test", "password": pw})
        assert r.status_code == 422, pw
        assert msg in r.json()["error"]["fields"]["password"], (pw, r.json())


def test_unicode_passwords_allowed(client):
    r = client.post("/api/auth/register", json={"username": "uni", "email": "u@example.test",
                                                "password": "пароль-çok-güçlü-🔐-ok"})
    assert r.status_code == 201


def test_invalid_username_and_email(client):
    r = client.post("/api/auth/register", json={"username": "a b", "email": "nope", "password": STRONG_PASSWORD})
    assert r.status_code == 422
    assert set(r.json()["error"]["fields"]) >= {"username", "email"}


def test_duplicate_registration(h, client):
    h.register("alice")
    r = client.post("/api/auth/register", json={"username": "ALICE", "email": "x@example.test",
                                                "password": STRONG_PASSWORD})
    assert r.status_code == 409


def test_registration_rate_limited(h, client, database):
    from app.models import SecuritySetting

    db = database.session()
    db.add(SecuritySetting(key="register_ip_limit_per_hour", value="2"))
    db.commit()
    h.register("user1")
    h.register("user2")
    r = client.post("/api/auth/register", json={"username": "user3", "email": "u3@example.test",
                                                "password": STRONG_PASSWORD})
    assert r.status_code == 429
