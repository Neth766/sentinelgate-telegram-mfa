"""Migrations and database-failure behaviour."""

from __future__ import annotations

from sqlalchemy import create_engine, inspect
from sqlalchemy.exc import OperationalError

from app.db import Base


def test_migrations_create_full_schema(tmp_path):
    from app.main import run_migrations

    url = f"sqlite:///{tmp_path / 'mig.db'}"
    run_migrations(url)
    tables = set(inspect(create_engine(url)).get_table_names())
    assert set(Base.metadata.tables) <= tables


def test_database_outage_returns_503(app, client):
    from app.db import get_db

    def broken():
        raise OperationalError("SELECT 1", {}, Exception("database is locked"))
        yield  # pragma: no cover

    app.dependency_overrides[get_db] = broken
    r = client.post("/api/auth/login", json={"identifier": "alice", "password": "whatever-123"})
    assert r.status_code == 503
    assert "locked" not in r.text
    app.dependency_overrides.clear()


def test_config_refuses_unsafe_production():
    import pytest

    from app.config import Settings

    with pytest.raises(ValueError):
        Settings(environment="production", secret_key="x" * 40, telegram_mode="dev_outbox")
    with pytest.raises(ValueError):
        Settings(secret_key="short")
