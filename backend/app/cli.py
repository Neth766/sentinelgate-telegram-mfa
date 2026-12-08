"""SentinelGate management CLI.

    python -m app.cli init-env            # create backend/.env with fresh random secrets
    python -m app.cli migrate             # apply database migrations
    python -m app.cli create-admin        # interactive admin creation
    python -m app.cli promote USERNAME    # grant admin role to an existing user
    python -m app.cli seed-demo           # demo users + clearly-flagged demo events (dev only)
    python -m app.cli serve [--port 8000] # run the API server
    python -m app.cli poll                # run the Telegram long-polling worker standalone
    python -m app.cli set-webhook         # register SG_PUBLIC_URL/api/telegram/webhook with Telegram
    python -m app.cli webhook-info | delete-webhook
"""

from __future__ import annotations

import argparse
import getpass
import json
import random
import secrets
import shutil
import sys
from datetime import timedelta
from pathlib import Path

BACKEND = Path(__file__).resolve().parent.parent


def cmd_init_env(args) -> int:
    env = BACKEND / ".env"
    if env.exists() and not args.force:
        print(f"{env} already exists (use --force to overwrite).")
        return 1
    example = (BACKEND / ".env.example").read_text(encoding="utf-8")
    out = []
    for line in example.splitlines():
        if line.startswith("SG_SECRET_KEY="):
            line = f"SG_SECRET_KEY={secrets.token_urlsafe(48)}"
        elif line.startswith("SG_TELEGRAM_WEBHOOK_SECRET=") and "change" in line:
            line = f"# SG_TELEGRAM_WEBHOOK_SECRET={secrets.token_urlsafe(32)}"
        out.append(line)
    env.write_text("\n".join(out) + "\n", encoding="utf-8")
    print(f"Wrote {env} with freshly generated secrets. Never commit this file.")
    return 0


def _db():
    from app.config import get_settings
    from app.db import init_database

    return init_database(get_settings().database_url)


def cmd_migrate(args) -> int:
    from app.main import run_migrations

    db = _db()
    run_migrations(db.url)
    print("Database is up to date.")
    return 0


def _create_user(username: str, email: str, password: str, role: str, *, is_demo: bool = False):
    from app.models import User
    from app.security import passwords
    from app.services.auth import EMAIL_RE, USERNAME_RE, normalize_email, normalize_username

    db = _db().session()
    uname, mail = normalize_username(username), normalize_email(email)
    if not USERNAME_RE.fullmatch(uname) or not EMAIL_RE.fullmatch(mail):
        raise SystemExit("Invalid username or email.")
    probs = passwords.password_problems(password, username=uname, email=mail)
    if probs:
        raise SystemExit("Password rejected: " + " ".join(probs))
    from sqlalchemy import or_, select

    if db.scalar(select(User).where(or_(User.username == uname, User.email == mail))):
        raise SystemExit("A user with that username or email already exists.")
    u = User(username=uname, email=mail, display_name=uname, password_hash=passwords.hash_password(password),
             role=role, is_demo=is_demo)
    db.add(u)
    db.commit()
    return db, u


def cmd_create_admin(args) -> int:
    from app.services.audit import audit

    username = args.username or input("Admin username: ")
    email = args.email or input("Admin email: ")
    pw = getpass.getpass("Password (min 12 chars): ")
    if pw != getpass.getpass("Repeat password: "):
        print("Passwords do not match.")
        return 1
    db, u = _create_user(username, email, pw, "admin")
    audit(db, "admin.created_via_cli", severity="warning", subject_id=u.id, details={"username": u.username}, commit=True)
    print(f"Admin '{u.username}' created. Sign in and link Telegram to complete enrolment.")
    return 0


def cmd_promote(args) -> int:
    from sqlalchemy import select

    from app.models import User
    from app.services.audit import audit

    db = _db().session()
    u = db.scalar(select(User).where(User.username == args.username.lower()))
    if not u:
        print("No such user.")
        return 1
    u.role = "admin"
    audit(db, "admin.promoted_via_cli", severity="warning", subject_id=u.id, commit=True)
    print(f"'{u.username}' is now an administrator.")
    return 0


def cmd_seed_demo(args) -> int:
    from app.config import get_settings
    from app.db import utcnow
    from app.models import AuditEvent, KnownDevice, TelegramIdentity
    from app.services import recovery

    s = get_settings()
    if s.environment == "production":
        print("Refusing to seed demo data in production.")
        return 1
    _db()
    from app.main import run_migrations

    run_migrations(_db().url)
    password = args.password or ("Demo-" + secrets.token_urlsafe(9))
    created = []
    specs = [("demo.admin", "admin", 990001), ("demo.alice", "user", 990002), ("demo.bob", "user", 990003),
             ("demo.carol", "user", None)]
    db = None
    for name, role, tg_id in specs:
        try:
            db, u = _create_user(name, f"{name}@example.test", password, role, is_demo=True)
        except SystemExit as exc:
            print(f"skip {name}: {exc}")
            continue
        if tg_id:
            db.add(TelegramIdentity(user_id=u.id, telegram_user_id=tg_id, chat_id=tg_id,
                                    display_name=f"{name.split('.')[1].title()} (demo)", username=name.replace('.', '_')))
            u.mfa_enabled = True
            db.flush()
            recovery.generate(db, u)
        db.add(KnownDevice(user_id=u.id, device_hash=secrets.token_hex(32), label="Chrome 131 on Windows",
                           last_ip="203.0.113.10"))
        db.commit()
        created.append((u, tg_id))
    if db is None:
        print("Nothing created (demo users already exist).")
        return 0
    rng = random.Random(42)
    now = utcnow()
    kinds = [("login.success", "info", "success", 14), ("login.password_failed", "warning", "failure", 5),
             ("login.otp_failed", "warning", "failure", 3), ("login.challenge_resent", "info", "success", 2),
             ("login.suspicious", "warning", "success", 1), ("login.denied_by_user", "critical", "failure", 0.3),
             ("telegram.delivery_failed", "warning", "failure", 0.5)]
    ids = [u.id for u, _ in created]
    for day in range(14):
        for et, sev, outc, rate in kinds:
            for _ in range(int(rng.random() * rate * 2)):
                ts = now - timedelta(days=day, minutes=rng.randint(0, 1439))
                db.add(AuditEvent(event_type=et, severity=sev, outcome=outc, subject_user_id=rng.choice(ids),
                                  ip=f"198.51.100.{rng.randint(2, 250)}", user_agent="Demo data", created_at=ts,
                                  details=json.dumps({"demo": True}), is_demo=True))
    db.commit()
    print("Demo data created (flagged is_demo=true and labelled in the UI).")
    print(f"Demo users: {', '.join(u.username for u, _ in created)}")
    print(f"Shared demo password: {password}")
    print("Simulated Telegram user ids: " + ", ".join(f"{u.username}={t}" for u, t in created if t))
    return 0


def cmd_serve(args) -> int:
    import uvicorn

    uvicorn.run("app.main:factory", factory=True, host=args.host, port=args.port, reload=args.reload,
                proxy_headers=False)
    return 0


def _tg():
    from app.config import get_settings
    from app.telegram.service import build_telegram_service

    return build_telegram_service(get_settings())


def cmd_poll(args) -> int:
    from app.telegram.polling import run_forever

    _db()
    run_forever(_tg())
    return 0


def cmd_set_webhook(args) -> int:
    from app.config import get_settings

    s = get_settings()
    if not s.telegram_webhook_secret:
        print("SG_TELEGRAM_WEBHOOK_SECRET is required.")
        return 1
    url = s.public_url.rstrip("/") + "/api/telegram/webhook"
    _tg().call("setWebhook", {"url": url, "secret_token": s.telegram_webhook_secret.get_secret_value(),
                              "allowed_updates": ["message", "callback_query"], "drop_pending_updates": False,
                              "max_connections": 20})
    print(f"Webhook registered: {url}")
    return 0


def cmd_webhook_info(args) -> int:
    info = _tg().call("getWebhookInfo", {})
    print(json.dumps(info, indent=2))
    return 0


def cmd_delete_webhook(args) -> int:
    _tg().call("deleteWebhook", {"drop_pending_updates": False})
    print("Webhook removed.")
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python -m app.cli")
    sub = p.add_subparsers(dest="cmd", required=True)
    e = sub.add_parser("init-env")
    e.add_argument("--force", action="store_true")
    sub.add_parser("migrate")
    a = sub.add_parser("create-admin")
    a.add_argument("--username")
    a.add_argument("--email")
    pr = sub.add_parser("promote")
    pr.add_argument("username")
    sd = sub.add_parser("seed-demo")
    sd.add_argument("--password", help="Shared demo password (default: random, printed once)")
    sv = sub.add_parser("serve")
    sv.add_argument("--host", default="127.0.0.1")
    sv.add_argument("--port", type=int, default=8000)
    sv.add_argument("--reload", action="store_true")
    sub.add_parser("poll")
    sub.add_parser("set-webhook")
    sub.add_parser("webhook-info")
    sub.add_parser("delete-webhook")
    args = p.parse_args(argv)
    handler = {"init-env": cmd_init_env, "migrate": cmd_migrate, "create-admin": cmd_create_admin,
               "promote": cmd_promote, "seed-demo": cmd_seed_demo, "serve": cmd_serve, "poll": cmd_poll,
               "set-webhook": cmd_set_webhook, "webhook-info": cmd_webhook_info,
               "delete-webhook": cmd_delete_webhook}[args.cmd]
    return handler(args)


if __name__ == "__main__":
    sys.exit(main())

_ = shutil
