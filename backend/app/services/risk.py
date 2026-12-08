"""Login risk signals. Signals inform notifications and monitoring; they are
never treated as proof of identity, and never relax the second factor."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app.db import utcnow
from app.models import KnownDevice, Session, User
from app.security.request_context import RequestMeta, network_prefix


@dataclass
class RiskAssessment:
    score: int = 0
    reasons: list[str] = field(default_factory=list)

    @property
    def level(self) -> str:
        return "high" if self.score >= 60 else "medium" if self.score >= 30 else "low"


def known_device(db: DbSession, user_id: int, device_hash: str | None) -> KnownDevice | None:
    if not device_hash:
        return None
    return db.scalar(select(KnownDevice).where(
        KnownDevice.user_id == user_id, KnownDevice.device_hash == device_hash))


def assess(db: DbSession, user: User, meta: RequestMeta, recent_failures: int) -> RiskAssessment:
    r = RiskAssessment()
    if known_device(db, user.id, meta.device_hash) is None:
        r.score += 30
        r.reasons.append("New device")
    since = utcnow() - timedelta(days=90)
    prefix = network_prefix(meta.ip)
    seen_ips = db.scalars(select(Session.ip).where(
        Session.user_id == user.id, Session.created_at > since, Session.mfa_level != "enrollment")).all()
    if seen_ips and prefix not in {network_prefix(i) for i in seen_ips}:
        r.score += 20
        r.reasons.append("New network")
    if recent_failures >= 3:
        r.score += 30
        r.reasons.append(f"{recent_failures} recent failed password attempts")
    return r
