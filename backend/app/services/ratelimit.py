"""Database-backed rate limiting and progressive delays.

Fixed-window counters live in the database so limits hold across multiple
worker processes. Progressive delays (instead of hard lockouts) bound the cost
of account-lockout denial-of-service: an attacker can slow an identifier down,
but a user on a previously-verified device uses a separate throttle key.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from datetime import timedelta

from sqlalchemy import delete, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session as DbSession

from app.db import utcnow
from app.models import RateLimitCounter, ThrottleState

MAX_DELAY_SECONDS = 900


@dataclass
class LimitResult:
    allowed: bool
    count: int
    limit: int
    retry_after: int


def hit(db: DbSession, key: str, limit: int, window_seconds: int, *, cost: int = 1) -> LimitResult:
    """Increment the counter for ``key`` and report whether the request is allowed."""
    now = int(time.time())
    window = now - (now % window_seconds)
    retry_after = window + window_seconds - now
    for _ in range(3):
        res = db.execute(
            update(RateLimitCounter)
            .where(RateLimitCounter.key == key, RateLimitCounter.window_start == window)
            .values(count=RateLimitCounter.count + cost)
        )
        if res.rowcount == 0:
            try:
                with db.begin_nested():
                    db.add(RateLimitCounter(key=key, window_start=window, count=cost))
            except IntegrityError:
                continue
        row = db.get(RateLimitCounter, (key, window), populate_existing=True)
        count = row.count if row else cost
        db.commit()
        return LimitResult(count <= limit, count, limit, max(retry_after, 1))
    return LimitResult(False, limit + 1, limit, max(retry_after, 1))


def peek(db: DbSession, key: str, window_seconds: int) -> int:
    now = int(time.time())
    window = now - (now % window_seconds)
    row = db.get(RateLimitCounter, (key, window))
    return row.count if row else 0


def purge_old_counters(db: DbSession, older_than_seconds: int = 86_400) -> None:
    db.execute(delete(RateLimitCounter).where(RateLimitCounter.window_start < int(time.time()) - older_than_seconds))
    db.commit()


# ---- progressive delay -----------------------------------------------------

def throttle_check(db: DbSession, key: str) -> int:
    """Return seconds the caller must wait (0 when allowed)."""
    st = db.get(ThrottleState, key)
    if st and st.blocked_until and st.blocked_until > utcnow():
        return max(1, int((st.blocked_until - utcnow()).total_seconds()))
    return 0


def throttle_failure(db: DbSession, key: str, free_failures: int) -> int:
    now = utcnow()
    st = db.get(ThrottleState, key)
    if st is None:
        st = ThrottleState(key=key, failures=0)
        db.add(st)
    # Failures decay after an hour of quiet.
    if st.last_failure_at and now - st.last_failure_at > timedelta(hours=1):
        st.failures = 0
    st.failures += 1
    st.last_failure_at = now
    delay = 0
    if st.failures >= free_failures:
        delay = min(2 ** (st.failures - free_failures), MAX_DELAY_SECONDS)
        st.blocked_until = now + timedelta(seconds=delay)
    db.commit()
    return delay


def throttle_reset(db: DbSession, key: str) -> None:
    st = db.get(ThrottleState, key)
    if st:
        db.delete(st)
        db.commit()


def recent_failures(db: DbSession, key: str) -> int:
    st = db.get(ThrottleState, key)
    if not st or not st.last_failure_at or utcnow() - st.last_failure_at > timedelta(hours=1):
        return 0
    return st.failures
