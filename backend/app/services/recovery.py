"""Recovery codes: 10 single-use, ~49-bit codes, stored as keyed MACs."""

from __future__ import annotations

import uuid

from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session as DbSession

from app.db import utcnow
from app.models import RecoveryCode, User
from app.security.crypto import generate_recovery_code, hash_recovery_code, normalize_recovery_code

CODE_COUNT = 10


def generate(db: DbSession, user: User) -> list[str]:
    db.execute(delete(RecoveryCode).where(RecoveryCode.user_id == user.id))
    batch = str(uuid.uuid4())
    codes: list[str] = []
    seen: set[str] = set()
    while len(codes) < CODE_COUNT:
        c = generate_recovery_code()
        if c in seen:
            continue
        seen.add(c)
        codes.append(c)
        db.add(RecoveryCode(user_id=user.id, code_hash=hash_recovery_code(user.public_id, c), batch_id=batch))
    db.flush()
    return codes


def remaining(db: DbSession, user_id: int) -> int:
    return db.scalar(select(func.count()).select_from(RecoveryCode).where(
        RecoveryCode.user_id == user_id, RecoveryCode.used_at.is_(None))) or 0


def find_unused(db: DbSession, user: User, code: str) -> RecoveryCode | None:
    norm = normalize_recovery_code(code)
    if len(norm) != 10 or not norm.isalnum():
        return None
    return db.scalar(select(RecoveryCode).where(
        RecoveryCode.user_id == user.id, RecoveryCode.code_hash == hash_recovery_code(user.public_id, norm),
        RecoveryCode.used_at.is_(None)))


def consume(db: DbSession, rc: RecoveryCode) -> bool:
    """Compare-and-set: a code can be consumed exactly once, even under concurrency."""
    res = db.execute(update(RecoveryCode).where(RecoveryCode.id == rc.id, RecoveryCode.used_at.is_(None))
                     .values(used_at=utcnow()))
    return res.rowcount == 1


def clear(db: DbSession, user_id: int) -> None:
    db.execute(delete(RecoveryCode).where(RecoveryCode.user_id == user_id))
