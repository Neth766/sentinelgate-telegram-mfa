"""Runtime security policy: env defaults overridable by admins within safe bounds."""

from __future__ import annotations

import json

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app.config import get_settings
from app.db import utcnow
from app.models import SecuritySetting


class SecurityPolicy(BaseModel):
    otp_ttl_seconds: int = Field(ge=60, le=600)
    otp_max_attempts: int = Field(ge=3, le=10)
    resend_cooldown_seconds: int = Field(ge=10, le=300)
    max_resends_per_transaction: int = Field(ge=0, le=5)
    login_transaction_ttl_seconds: int = Field(ge=120, le=1800)
    link_token_ttl_seconds: int = Field(ge=120, le=1800)
    login_ip_limit_per_15min: int = Field(ge=5, le=1000)
    login_failures_before_delay: int = Field(ge=3, le=20)
    register_ip_limit_per_hour: int = Field(ge=1, le=500)
    account_otp_failures_per_hour: int = Field(ge=5, le=100)


EDITABLE_KEYS = tuple(SecurityPolicy.model_fields.keys())


def _defaults() -> dict:
    s = get_settings()
    return {k: getattr(s, k) for k in EDITABLE_KEYS}


def get_policy(db: DbSession) -> SecurityPolicy:
    values = _defaults()
    for row in db.scalars(select(SecuritySetting)).all():
        if row.key in values:
            try:
                values[row.key] = json.loads(row.value)
            except ValueError:
                continue
    try:
        return SecurityPolicy(**values)
    except Exception:
        # A corrupted override must never weaken security: fall back to defaults.
        return SecurityPolicy(**_defaults())


def update_policy(db: DbSession, changes: dict, actor_id: int) -> tuple[SecurityPolicy, dict]:
    current = get_policy(db).model_dump()
    merged = {**current, **{k: v for k, v in changes.items() if k in EDITABLE_KEYS}}
    validated = SecurityPolicy(**merged)  # raises ValidationError on out-of-bounds values
    diff = {k: {"from": current[k], "to": v} for k, v in validated.model_dump().items() if current[k] != v}
    for key in diff:
        row = db.get(SecuritySetting, key)
        value = json.dumps(getattr(validated, key))
        if row:
            row.value, row.updated_at, row.updated_by = value, utcnow(), actor_id
        else:
            db.add(SecuritySetting(key=key, value=value, updated_by=actor_id))
    return validated, diff
