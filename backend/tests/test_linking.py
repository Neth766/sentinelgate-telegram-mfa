"""Secure Telegram account linking (THREAT_MODEL.md T-LINK-*)."""

from __future__ import annotations

from datetime import timedelta

from sqlalchemy import select, update

from app.db import utcnow
from app.models import TelegramIdentity, TelegramLinkRequest, User


def _start(client):
    r = client.post("/api/telegram/link/start")
    assert r.status_code == 200, r.text
    return r.json()


def test_link_flow_binds_numeric_id_and_upgrades_session(h, client, fake_tg, database):
    h.register("alice")
    info = h.link()
    assert len(info["recovery_codes"]) == 10
    db = database.session()
    ident = db.scalar(select(TelegramIdentity))
    assert ident.telegram_user_id == info["tg_id"]
    assert db.scalar(select(User)).mfa_enabled
    assert client.get("/api/auth/me").json()["session"]["mfa_level"] == "telegram"
    assert client.get("/api/account/overview").status_code == 200
    assert db.scalar(select(TelegramLinkRequest)).status == "confirmed"


def test_deep_link_format(h, client):
    h.register("alice")
    data = _start(client)
    assert data["deep_link"] == f"https://t.me/sentinel_test_bot?start={data['start_parameter']}"
    assert len(data["start_parameter"]) <= 64


def test_fake_linking_token_rejected(h, client, fake_tg, database):
    h.register("alice")
    r = h.webhook(h.start_update(4242, "/start " + "x" * 43))
    assert r.json()["outcome"] == "link_rejected"
    assert database.session().scalar(select(TelegramIdentity)) is None
    assert "invalid" in fake_tg.messages_to(4242)[-1]["text"]


def test_expired_link_token(h, client, fake_tg, database):
    h.register("alice")
    data = _start(client)
    db = database.session()
    db.execute(update(TelegramLinkRequest).values(expires_at=utcnow() - timedelta(seconds=1)))
    db.commit()
    r = h.webhook(h.start_update(4242, f"/start {data['start_parameter']}"))
    assert r.json()["outcome"] == "link_rejected"
    assert client.get(f"/api/telegram/link/{data['link_id']}").json()["status"] == "expired"


def test_replayed_link_token_cannot_be_claimed_twice(h, client, fake_tg, database):
    h.register("alice")
    data = _start(client)
    assert h.webhook(h.start_update(4242, f"/start {data['start_parameter']}")).json()["outcome"] == "link_claimed"
    # A second Telegram account replaying the same token is rejected.
    assert h.webhook(h.start_update(5353, f"/start {data['start_parameter']}")).json()["outcome"] == "link_rejected"
    req = database.session().scalar(select(TelegramLinkRequest))
    assert req.claimed_telegram_user_id == 4242


def test_link_token_single_use_after_confirmation(h, client, fake_tg):
    h.register("alice")
    data = _start(client)
    h.webhook(h.start_update(4242, f"/start {data['start_parameter']}"))
    client.post(f"/api/telegram/link/{data['link_id']}/confirm", json={"code": fake_tg.last_code(4242)})
    assert h.webhook(h.start_update(4242, f"/start {data['start_parameter']}")).json()["outcome"] == "link_rejected"


def test_duplicate_telegram_identity_rejected(h, make_client, fake_tg, database):
    a, b = make_client(), make_client()
    h.register("alice", a)
    info = h.link(a)
    h.register("bob", b)
    data = _start(b)
    r = h.webhook(h.start_update(info["tg_id"], f"/start {data['start_parameter']}"))
    assert r.json()["outcome"] == "link_duplicate_identity"
    assert b.get(f"/api/telegram/link/{data['link_id']}").json()["status"] == "rejected"
    assert len(database.session().scalars(select(TelegramIdentity)).all()) == 1


def test_confirmation_requires_same_session(h, make_client, fake_tg):
    """A leaked link token claimed by an attacker cannot be confirmed outside the owner's session."""
    victim, other = make_client(), make_client()
    h.register("alice", victim)
    data = _start(victim)
    h.webhook(h.start_update(6666, f"/start {data['start_parameter']}"))
    code = fake_tg.last_code(6666)
    h.register("mallory", other)
    r = other.post(f"/api/telegram/link/{data['link_id']}/confirm", json={"code": code})
    assert r.status_code == 404


def test_browser_cannot_supply_telegram_id(h, client, fake_tg, database):
    h.register("alice")
    data = _start(client)
    h.webhook(h.start_update(7777, f"/start {data['start_parameter']}"))
    r = client.post(f"/api/telegram/link/{data['link_id']}/confirm",
                    json={"code": fake_tg.last_code(7777), "telegram_user_id": 1})
    assert r.status_code == 200
    assert database.session().scalar(select(TelegramIdentity)).telegram_user_id == 7777


def test_wrong_confirmation_code_attempt_limit(h, client, fake_tg):
    h.register("alice")
    data = _start(client)
    h.webhook(h.start_update(4242, f"/start {data['start_parameter']}"))
    real = fake_tg.last_code(4242)
    wrong = "000000" if real != "000000" else "111111"
    for _ in range(4):
        assert client.post(f"/api/telegram/link/{data['link_id']}/confirm", json={"code": wrong}).status_code == 400
    r = client.post(f"/api/telegram/link/{data['link_id']}/confirm", json={"code": wrong})
    assert r.json()["error"]["code"] == "link_failed"
    r = client.post(f"/api/telegram/link/{data['link_id']}/confirm", json={"code": real})
    assert r.status_code == 400


def test_confirm_before_claim_rejected(h, client):
    h.register("alice")
    data = _start(client)
    r = client.post(f"/api/telegram/link/{data['link_id']}/confirm", json={"code": "123456"})
    assert r.json()["error"]["code"] == "link_not_claimed"


def test_relinking_requires_unlink_with_reauth(h, client, fake_tg, database):
    h.register("alice")
    h.link()
    assert client.post("/api/telegram/link/start").status_code == 409
    db = database.session()
    from app.models import Session

    db.execute(update(Session).values(reauth_at=utcnow() - timedelta(hours=1)))
    db.commit()
    r = client.delete("/api/telegram/link")
    assert r.status_code == 403 and r.json()["error"]["code"] == "reauth_required"
    h.reauth()
    r = client.delete("/api/telegram/link")
    assert r.status_code == 200
    assert client.get("/api/auth/me").json()["session"]["mfa_level"] == "enrollment"
    assert db.scalar(select(TelegramIdentity)) is None
    # Relink with a new Telegram account works.
    h.link(tg_id=8888)


def test_unlink_notifies_old_chat(h, client, fake_tg):
    h.register("alice")
    info = h.link()
    h.reauth()
    client.delete("/api/telegram/link")
    assert "unlinked" in fake_tg.messages_to(info["tg_id"])[-1]["text"]


def test_non_private_chat_and_bots_ignored(h, client):
    h.register("alice")
    data = _start(client)
    r = h.webhook(h.start_update(4242, f"/start {data['start_parameter']}", chat_type="group", chat_id=-100))
    assert r.json()["outcome"] == "ignored_non_private"
    assert client.get(f"/api/telegram/link/{data['link_id']}").json()["status"] == "pending"


def test_link_status_shows_claimant_for_user_verification(h, client):
    h.register("alice")
    data = _start(client)
    h.webhook(h.start_update(4242, f"/start {data['start_parameter']}", first_name="Real Alice"))
    st = client.get(f"/api/telegram/link/{data['link_id']}").json()
    assert st["status"] == "claimed" and st["telegram"]["display_name"] == "Real Alice"
    assert st["telegram"]["id_hint"].endswith("4242")
