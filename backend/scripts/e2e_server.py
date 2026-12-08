"""Start an isolated backend for browser E2E tests (fresh SQLite DB + demo data).

Used by frontend/playwright.config.ts. Never use for real deployments.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND))
db = BACKEND / "e2e.db"
for suffix in ("", "-wal", "-shm"):
    Path(f"{db}{suffix}").unlink(missing_ok=True)

os.environ.update({
    "SG_ENVIRONMENT": "development",
    "SG_DATABASE_URL": f"sqlite:///{db.as_posix()}",
    "SG_SECRET_KEY": os.environ.get("SG_SECRET_KEY", "e2e-only-secret-key-0123456789-abcdefgh"),
    "SG_TELEGRAM_MODE": "dev_outbox",
    "SG_PUBLIC_URL": "http://127.0.0.1:5174",
    "SG_ALLOWED_ORIGINS": '["http://127.0.0.1:5174","http://localhost:5174"]',
    "SG_REGISTER_IP_LIMIT_PER_HOUR": "200",
    "SG_LOGIN_IP_LIMIT_PER_15MIN": "500",
    "SG_RESEND_COOLDOWN_SECONDS": "10",
    "SG_ARGON2_MEMORY_KIB": "19456",
    "SG_ARGON2_TIME_COST": "2",
    "SG_ARGON2_PARALLELISM": "1",
})
os.chdir(BACKEND)

from app import cli  # noqa: E402

cli.main(["seed-demo", "--password", os.environ.get("SG_E2E_DEMO_PASSWORD", "Demo-Passphrase-2026")])
cli.main(["serve", "--port", "8001"])
