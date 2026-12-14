"""Business context: verifies membership, then switches the DB session's tenant to that business (RLS)."""

import uuid
from dataclasses import dataclass

from fastapi import Depends, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.deps import require_roles
from app.core.db import get_db, set_tenant
from app.core.errors import AppError
from app.finance.chart import ensure_ledger_setup
from app.models import Business, BusinessMember, User

NOT_FOUND = AppError(404, "business_not_found", "المشروع غير موجود", "Business not found")
owner_only = require_roles("owner")


@dataclass
class Ctx:
    db: AsyncSession
    user: User
    business_id: uuid.UUID
    is_demo: bool
    request: Request | None = None
    member_role: str = "owner"   # role inside this business (owner | member); AI tools check it


async def open_business(db: AsyncSession, user: User, business_id: uuid.UUID, request: Request | None = None) -> Ctx:
    set_tenant(db, user_id=user.id)
    await db.commit()
    role = (await db.execute(select(BusinessMember.member_role).where(
        BusinessMember.user_id == user.id, BusinessMember.business_id == business_id))).scalar_one_or_none()
    if role is None:
        raise NOT_FOUND
    set_tenant(db, user_id=user.id, business_id=business_id)
    await db.commit()
    is_demo, status = (await db.execute(select(Business.is_demo, Business.status).where(Business.id == business_id))).one()
    if status != "active":   # suspended/archived by an administrator
        raise AppError(403, "business_suspended", "هذا المشروع موقوف من إدارة النظام", "This business is suspended")
    await ensure_ledger_setup(db, business_id)
    await db.commit()
    return Ctx(db=db, user=user, business_id=business_id, is_demo=is_demo, request=request, member_role=role)


async def business_ctx(business_id: uuid.UUID, request: Request, user: User = Depends(owner_only),
                       db: AsyncSession = Depends(get_db)) -> Ctx:
    return await open_business(db, user, business_id, request)
