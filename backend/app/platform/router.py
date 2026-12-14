"""Plans, the business subscription (demonstration mode — no payment, no card, no external provider) and the
client-visible feature flags."""

from datetime import UTC, datetime, timedelta
from typing import Literal

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit.service import audit
from app.auth.deps import get_current_user
from app.core.db import get_db
from app.core.errors import AppError
from app.finance.deps import Ctx, business_ctx
from app.models import FeatureFlag, Plan, Subscription, User
from app.platform.config import require_flag
from app.platform.plans import FEATURE_LABELS, business_features, business_subscription, subscription_state

router = APIRouter(prefix="/api/v1", tags=["platform"])
CLIENT_FLAGS = ("passport_sharing", "ai_voice", "subscription_demo_checkout", "econ_live_source")


def plan_out(p: Plan) -> dict:
    return {"code": p.code, "tier": p.tier, "audience": p.audience, "name": {"ar": p.name_ar, "en": p.name_en},
            "monthly_price_baisa": p.monthly_price_baisa, "annual_price_baisa": p.annual_price_baisa,
            "prices_illustrative": p.prices_illustrative, "features": p.features,
            "feature_labels": {f: {"ar": FEATURE_LABELS[f][0], "en": FEATURE_LABELS[f][1]} for f in p.features
                               if f in FEATURE_LABELS}}


@router.get("/plans")
async def plans(user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)) -> dict:  # noqa: ARG001
    rows = (await db.execute(select(Plan).order_by(Plan.sort))).scalars().all()
    return {"plans": [plan_out(p) for p in rows], "payments": "demo_mode",
            "note": {"ar": "أسعار مقترحة للتوضيح فقط. وضع العرض التجريبي: لا يتم أي دفع فعلي.",
                     "en": "Illustrative proposed prices only. Demonstration mode: no real payment is taken."}}


@router.get("/flags")
async def client_flags(user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)) -> dict:  # noqa: ARG001
    rows = (await db.execute(select(FeatureFlag.key, FeatureFlag.enabled).where(
        FeatureFlag.key.in_(CLIENT_FLAGS)))).all()
    return {k: v for k, v in rows}


def sub_out(sub: Subscription | None, code: str, state: str, features: set[str]) -> dict:
    return {"plan": code, "state": state, "features": sorted(features),
            "subscription": None if sub is None else {
                "plan_code": sub.plan_code, "cycle": sub.cycle, "status": sub.status, "price_baisa": sub.price_baisa,
                "started_at": sub.started_at.isoformat() if sub.started_at else None,
                "current_period_end": sub.current_period_end.isoformat() if sub.current_period_end else None,
                "trial_ends_at": sub.trial_ends_at.isoformat() if sub.trial_ends_at else None,
                "demo_mode": sub.demo_mode}}


@router.get("/businesses/{business_id}/subscription")
async def get_subscription(ctx: Ctx = Depends(business_ctx)) -> dict:
    sub = await business_subscription(ctx.db, ctx.business_id)
    code, state = subscription_state(sub)
    _, feats = await business_features(ctx.db, ctx.business_id)
    return sub_out(sub, code, state, feats)


class ChangeIn(BaseModel):
    plan_code: Literal["free", "professional"]
    cycle: Literal["monthly", "annual"] = "monthly"
    confirm_demo: bool   # the owner acknowledges that this is a demonstration without payment


@router.post("/businesses/{business_id}/subscription")
async def change_subscription(data: ChangeIn, request: Request, ctx: Ctx = Depends(business_ctx)) -> dict:
    """Demonstration checkout: switches the plan immediately, records the illustrative price, never charges."""
    if ctx.member_role != "owner":
        raise AppError(403, "forbidden", "تغيير الخطة لمالك المشروع فقط", "Only the business owner can change the plan")
    await require_flag(ctx.db, "subscription_demo_checkout")
    if not data.confirm_demo:
        raise AppError(422, "demo_confirmation_required", "يجب تأكيد أن هذا عرض تجريبي بلا دفع",
                       "Please confirm this is a demonstration without payment")
    plan = await ctx.db.get(Plan, data.plan_code)
    assert plan is not None and plan.audience == "business"
    now = datetime.now(UTC)
    sub = await business_subscription(ctx.db, ctx.business_id)
    before = None if sub is None else {"plan": sub.plan_code, "status": sub.status, "cycle": sub.cycle}
    price = plan.monthly_price_baisa if data.cycle == "monthly" else plan.annual_price_baisa
    end = now + timedelta(days=30 if data.cycle == "monthly" else 365)
    if sub is None:
        sub = Subscription(business_id=ctx.business_id, plan_code=plan.code)
        ctx.db.add(sub)
    sub.plan_code, sub.cycle, sub.status, sub.price_baisa = plan.code, data.cycle, "active", price
    sub.started_at, sub.current_period_end, sub.trial_ends_at, sub.demo_mode = now, end, None, True
    sub.updated_by = ctx.user.id
    await audit(ctx.db, "subscription.changed", request=request, actor_user_id=ctx.user.id,
                business_id=ctx.business_id, target_type="subscription",
                meta={"before": before, "after": {"plan": plan.code, "cycle": data.cycle}, "demo_mode": True,
                      "illustrative_price_baisa": price})
    await ctx.db.commit()
    code, state = subscription_state(sub)
    _, feats = await business_features(ctx.db, ctx.business_id)
    return sub_out(sub, code, state, feats)
