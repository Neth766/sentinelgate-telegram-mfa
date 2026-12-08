from __future__ import annotations

import os

# Test configuration must be in place before any app module reads settings.
os.environ.update({
    "SG_ENVIRONMENT": "test",
    "SG_SECRET_KEY": "test-secret-key-0123456789-abcdefghijklmnop",
    "SG_TELEGRAM_MODE": "webhook",
    "SG_TELEGRAM_BOT_TOKEN": "123456789:AAtestTOKENtestTOKENtestTOKENtest123",
    "SG_TELEGRAM_BOT_USERNAME": "sentinel_test_bot",
    "SG_TELEGRAM_WEBHOOK_SECRET": "webhook-secret-for-tests-0123456789",
    "SG_TELEGRAM_PER_CHAT_INTERVAL_SECONDS": "0",
    "SG_TELEGRAM_GLOBAL_RATE_PER_SECOND": "0",
    "SG_ARGON2_TIME_COST": "1",
    "SG_ARGON2_MEMORY_KIB": "1024",
    "SG_ARGON2_PARALLELISM": "1",
    "SG_PUBLIC_URL": "http://testserver",
    "SG_ALLOWED_ORIGINS": '["http://testserver"]',
})

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.config import get_settings  # noqa: E402
from app.db import Base, init_database  # noqa: E402
from app.main import create_app  # noqa: E402
from app.telegram.client import BotApiTransport  # noqa: E402
from app.telegram.service import TelegramService  # noqa: E402
from tests.fakes import FakeTelegram, Helpers  # noqa: E402


@pytest.fixture
def settings():
    s = get_settings()
    snapshot = s.model_dump()
    yield s
    for k, v in snapshot.items():  # undo per-test tweaks
        object.__setattr__(s, k, v)


@pytest.fixture
def database(tmp_path):
    db = init_database(f"sqlite:///{tmp_path / 'test.db'}")
    Base.metadata.create_all(db.engine)
    yield db
    db.engine.dispose()


@pytest.fixture
def fake_tg():
    return FakeTelegram()


@pytest.fixture
def tg_service(fake_tg, settings):
    import httpx

    transport = BotApiTransport(settings.telegram_bot_token.get_secret_value(),
                                http_client=httpx.Client(transport=httpx.MockTransport(fake_tg.handler)))
    return TelegramService(transport, settings, sleep=lambda s: fake_tg.sleeps.append(s))


@pytest.fixture
def app(database, tg_service):
    return create_app(telegram=tg_service, start_workers=False, migrate=False)


@pytest.fixture
def client(app):
    with TestClient(app) as c:
        Helpers.prime_csrf(c)
        yield c


@pytest.fixture
def make_client(app):
    clients = []

    def _make():
        c = TestClient(app)
        c.__enter__()
        Helpers.prime_csrf(c)
        clients.append(c)
        return c

    yield _make
    for c in clients:
        c.__exit__(None, None, None)


@pytest.fixture
def h(client, fake_tg, database, make_client):
    return Helpers(client, fake_tg, database, make_client)
