"""Audit logging helper. Metadata must never contain secrets; keys are filtered defensively."""

import uuid

from fastapi import Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.http import client_ip
from app.core.logging import SENSITIVE_KEYS
from app.core.security import hash_ip
from app.models import AuditLog


async def audit(db: AsyncSession, action: str, *, request: Request | None = None,
                actor_user_id: uuid.UUID | None = None, actor_type: str = "user",
                business_id: uuid.UUID | None = None, target_type: str | None = None,
                target_id: str | None = None, meta: dict | None = None) -> None:
    clean = {k: v for k, v in (meta or {}).items() if k.lower() not in SENSITIVE_KEYS}
    db.add(AuditLog(
        action=action, actor_user_id=actor_user_id, actor_type=actor_type, business_id=business_id,
        target_type=target_type, target_id=target_id, meta=clean,
        ip_hash=hash_ip(client_ip(request)) if request else None,
        request_id=getattr(request.state, "request_id", None) if request else None,
    ))
