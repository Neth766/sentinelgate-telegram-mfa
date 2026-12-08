"""Deterministic fake of the Telegram Bot API (tests only) plus flow helpers."""

from __future__ import annotations

import itertools
import json
import re
import secrets
import time
from dataclasses import dataclass, field

import httpx

WEBHOOK_SECRET = "webhook-secret-for-tests-0123456789"


@dataclass
class FakeTelegram:
    sent: list[dict] = field(default_factory=list)
    calls: list[tuple[str, dict]] = field(default_factory=list)
    failures: list[tuple[int, dict] | str] = field(default_factory=list)  # queued responses
    sleeps: list[float] = field(default_factory=list)
    _ids: itertools.count = field(default_factory=lambda: itertools.count(100))

    def fail_with(self, *responses) -> None:
        """Queue failures: (status, body) tuples or "timeout"."""
        self.failures.extend(responses)

    def handler(self, request: httpx.Request) -> httpx.Response:
        method = request.url.path.rsplit("/", 1)[-1]
        payload = json.loads(request.content or b"{}")
        self.calls.append((method, payload))
        if method == "sendMessage" and self.failures:
            f = self.failures.pop(0)
            if f == "timeout":
                raise httpx.ReadTimeout("timed out", request=request)
            status, body = f
            return httpx.Response(status, json=body)
        if method == "sendMessage":
            mid = next(self._ids)
            self.sent.append({**payload, "message_id": mid})
            return httpx.Response(200, json={"ok": True, "result": {"message_id": mid, "chat": {"id": payload["chat_id"]}}})
        if method == "getMe":
            return httpx.Response(200, json={"ok": True, "result": {"id": 1, "is_bot": True, "username": "sentinel_test_bot"}})
        return httpx.Response(200, json={"ok": True, "result": True})

    def messages_to(self, chat_id: int) -> list[dict]:
        return [m for m in self.sent if m["chat_id"] == chat_id]

    def last_code(self, chat_id: int) -> str:
        for m in reversed(self.messages_to(chat_id)):
            found = re.search(r"<code>(\d{6,8})</code>", m["text"])
            if found:
                return found.group(1)
        raise AssertionError(f"no code sent to chat {chat_id}")


BLOCKED = (403, {"ok": False, "error_code": 403, "description": "Forbidden: bot was blocked by the user"})
SERVER_ERROR = (502, {"ok": False, "error_code": 502, "description": "Bad Gateway"})
RATE_LIMITED = (429, {"ok": False, "error_code": 429, "description": "Too Many Requests: retry after 2",
                      "parameters": {"retry_after": 2}})

STRONG_PASSWORD = "correct horse battery staple"


class Helpers:
    def __init__(self, client, fake, database, make_client) -> None:
        self.client = client
        self.fake = fake
        self.database = database
        self.make_client = make_client
        self._tg_ids = itertools.count(5_000_001)

    @staticmethod
    def prime_csrf(c) -> str:
        token = c.get("/api/auth/csrf").json()["csrf_token"]
        c.headers["X-CSRF-Token"] = token
        return token

    def db(self):
        return self.database.session()

    # ---- telegram -------------------------------------------------------
    def webhook(self, update: dict, secret: str = WEBHOOK_SECRET, client=None):
        c = client or self.client
        return c.post("/api/telegram/webhook", json=update,
                      headers={"X-Telegram-Bot-Api-Secret-Token": secret})

    def start_update(self, tg_id: int, text: str, first_name: str = "Tess", chat_type: str = "private",
                     chat_id: int | None = None) -> dict:
        return {"update_id": secrets.randbelow(2**40), "message": {
            "message_id": 1, "date": int(time.time()), "text": text,
            "chat": {"id": chat_id if chat_id is not None else tg_id, "type": chat_type},
            "from": {"id": tg_id, "is_bot": False, "first_name": first_name, "username": f"user{tg_id}"}}}

    def callback_update(self, tg_id: int, data: str) -> dict:
        return {"update_id": secrets.randbelow(2**40), "callback_query": {
            "id": str(secrets.randbelow(2**40)), "data": data,
            "from": {"id": tg_id, "is_bot": False, "first_name": "Tess"}}}

    # ---- flows ----------------------------------------------------------
    def register(self, username: str, client=None, password: str = STRONG_PASSWORD):
        c = client or self.client
        r = c.post("/api/auth/register", json={"username": username, "email": f"{username}@example.test",
                                                "password": password})
        assert r.status_code == 201, r.text
        return r

    def link(self, client=None, tg_id: int | None = None) -> dict:
        c = client or self.client
        tg_id = tg_id or next(self._tg_ids)
        start = c.post("/api/telegram/link/start")
        assert start.status_code == 200, start.text
        data = start.json()
        assert self.webhook(self.start_update(tg_id, f"/start {data['start_parameter']}")).status_code == 200
        code = self.fake.last_code(tg_id)
        r = c.post(f"/api/telegram/link/{data['link_id']}/confirm", json={"code": code})
        assert r.status_code == 200, r.text
        return {"tg_id": tg_id, "recovery_codes": r.json()["recovery_codes"], "link_id": data["link_id"]}

    def enrolled_user(self, username: str, client=None) -> dict:
        c = client or self.client
        self.register(username, c)
        info = self.link(c)
        c.post("/api/auth/logout")
        return info

    def begin_login(self, username: str, client=None, password: str = STRONG_PASSWORD):
        c = client or self.client
        return c.post("/api/auth/login", json={"identifier": username, "password": password})

    def full_login(self, username: str, tg_id: int, client=None) -> None:
        c = client or self.client
        r = self.begin_login(username, c)
        assert r.status_code == 200 and r.json()["status"] == "mfa_required", r.text
        body = r.json()
        v = c.post("/api/auth/login/verify", json={"transaction_id": body["transaction_id"],
                                                   "challenge_id": body["challenge"]["id"],
                                                   "code": self.fake.last_code(tg_id)})
        assert v.status_code == 200, v.text

    def reauth(self, client=None) -> None:
        c = client or self.client
        assert c.post("/api/auth/reauth", json={"password": STRONG_PASSWORD}).status_code == 200

    def make_admin(self, username: str) -> None:
        from sqlalchemy import select

        from app.models import User

        db = self.db()
        u = db.scalar(select(User).where(User.username == username))
        u.role = "admin"
        db.commit()
        db.close()
