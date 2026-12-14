"""Guided judge demonstration (Phase 6). Enabled only with DEMO_MODE=true (refused in production).

* GET  /api/v1/demo/status                        public: whether demo mode is on, and the fictional profiles
* POST /api/v1/demo/start                         one-click sign-in to a FICTIONAL demo account (never staff/admin)
* POST /api/v1/businesses/{id}/demo/reset         owner of a demo business: confirmed reset to the seeded state

The one-click sign-in issues a normal session (same cookies, same RBAC/RLS) for accounts whose email is on the
reserved demo domain and that are flagged is_demo. The administrator and support accounts are never offered.
"""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit.service import audit
from app.auth import service as auth_service
from app.auth.schemas import UserOut
from app.core.config import get_settings
from app.core.db import get_db, set_tenant
from app.core.errors import AppError
from app.core.ratelimit import limiter
from app.demo.seed import OWNERS, demo_email, populate, purge_demo_finance
from app.finance.deps import Ctx, business_ctx, open_business
from app.models import Business, User

router = APIRouter(tags=["demo"])

# The three featured judge profiles, then the two institutional roles of the tour. Never admin/support.
FEATURED = ("umsalem", "aisha", "maryam")
INSTITUTIONAL = {"financier": "financier", "analyst": "econ_analyst"}
Account = Literal["umsalem", "aisha", "maryam", "financier", "analyst"]

DISABLED = AppError(404, "demo_disabled", "وضع العرض التوضيحي غير مفعّل في هذا التشغيل",
                    "Demo mode is not enabled on this deployment")


def _require_demo_mode() -> None:
    s = get_settings()
    if not s.demo_mode or s.app_env == "production":
        raise DISABLED


@router.get("/api/v1/demo/status")
async def status() -> dict:
    s = get_settings()
    enabled = s.demo_mode and s.app_env != "production"
    if not enabled:
        return {"enabled": False}
    profiles = []
    for key in FEATURED:
        o = next(u for u in OWNERS if u["email"] == key)
        b = o["business"]
        profiles.append({"account": key, "business": b.name, "category": b.category, "wilayat": b.wilayat,
                         "products": b.products_description})
    return {"enabled": True, "profiles": profiles, "institutional": list(INSTITUTIONAL)}


class StartIn(BaseModel):
    account: Account


@router.post("/api/v1/demo/start", response_model=UserOut)
@limiter.limit("30/minute")
async def start(request: Request, response: Response, data: StartIn, db: AsyncSession = Depends(get_db)):
    _require_demo_mode()
    user = (await db.execute(select(User).where(User.email == demo_email(data.account)))).scalar_one_or_none()
    expected = INSTITUTIONAL.get(data.account, "owner")
    if user is None or not user.is_demo or user.role != expected or user.status != "active":
        raise AppError(404, "demo_account_missing", "الحساب التجريبي غير موجود — شغّل scripts/seed-demo.sh",
                       "Demo account not found — run scripts/seed-demo.sh")
    set_tenant(db, user_id=user.id)
    await auth_service.issue_session(db, user, request, response)
    await audit(db, "auth.demo_login", request=request, actor_user_id=user.id, meta={"account": data.account})
    await db.commit()
    return await auth_service.build_me(db, user)


class ResetIn(BaseModel):
    confirm: str


@router.post("/api/v1/businesses/{business_id}/demo/reset")
@limiter.limit("5/minute")
async def reset(request: Request, data: ResetIn, ctx: Ctx = Depends(business_ctx)) -> dict:
    _require_demo_mode()
    if not ctx.is_demo or not ctx.user.is_demo:
        raise AppError(403, "not_demo_business", "إعادة الضبط متاحة لمشاريع العرض التجريبية فقط",
                       "Reset is only available for demonstration businesses")
    if ctx.member_role != "owner":
        raise AppError(403, "owner_only", "صاحب المشروع فقط يمكنه إعادة الضبط", "Only the owner can reset")
    if data.confirm != "RESET":
        raise AppError(422, "confirmation_required", "يلزم تأكيد صريح لإعادة ضبط بيانات العرض",
                       "Explicit confirmation is required to reset demo data")
    db = ctx.db
    category = (await db.execute(select(Business.category).where(Business.id == ctx.business_id))).scalar_one()
    await audit(db, "demo.reset_requested", request=request, actor_user_id=ctx.user.id, business_id=ctx.business_id,
                target_type="business", target_id=str(ctx.business_id))
    await db.commit()
    await purge_demo_finance([ctx.business_id])
    # the ledger setup (accounts, categories) is recreated by open_business, exactly like a first visit
    fresh = await open_business(db, ctx.user, ctx.business_id, request)
    stats = await populate(fresh, category)
    await audit(db, "demo.reset", request=request, actor_user_id=ctx.user.id, business_id=ctx.business_id,
                target_type="business", target_id=str(ctx.business_id), meta=stats)
    await db.commit()
    return {"reset": True, **stats}
