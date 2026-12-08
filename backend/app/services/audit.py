"""Security audit trail. Details are sanitised; secrets are never persisted."""

from __future__ import annotations

import json
import logging
from typing import Any

from sqlalchemy.orm import Session as DbSession

from app.models import AuditEvent
from app.security.redaction import sanitize_details
from app.security.request_context import RequestMeta

log = logging.getLogger("sentinelgate.audit")

SEVERITIES = ("info", "warning", "critical")


def audit(
    db: DbSession,
    event_type: str,
    *,
    severity: str = "info",
    outcome: str = "success",
    actor_id: int | None = None,
    subject_id: int | None = None,
    meta: RequestMeta | None = None,
    details: dict[str, Any] | None = None,
    commit: bool = False,
) -> AuditEvent:
    assert severity in SEVERITIES
    clean = sanitize_details(details)
    ev = AuditEvent(
        event_type=event_type,
        severity=severity,
        outcome=outcome,
        actor_user_id=actor_id,
        subject_user_id=subject_id,
        ip=meta.ip if meta else "",
        user_agent=meta.user_agent[:512] if meta else "",
        request_id=meta.request_id if meta else "",
        details=json.dumps(clean, sort_keys=True),
    )
    db.add(ev)
    if commit:
        db.commit()
    log.info(
        "audit event=%s severity=%s outcome=%s subject=%s actor=%s",
        event_type, severity, outcome, subject_id, actor_id,
    )
    return ev
