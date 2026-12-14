"""Freemium plans and entitlements (demonstration mode: no payment is ever taken).

A business's effective plan: its subscription if active (or in trial before `trial_ends_at`), otherwise Free.
Entitlements are checked on the server for every gated endpoint (402 plan_required); the UI only mirrors them.
Institutional licences belong to organizations and gate the financier and economic portals.
"""

import uuid
from datetime import UTC, datetime, timedelta

from fastapi import Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.finance.deps import Ctx, business_ctx
from app.models import Plan, Subscription
from app.platform.config import setting

FEATURE_LABELS = {
    "records": ("السجلات المالية الأساسية", "Basic financial records"),
    "manual_transactions": ("المعاملات اليدوية", "Manual transactions"),
    "voice_basic": ("التسجيل الصوتي الأساسي", "Basic voice recording"),
    "dashboard_basic": ("لوحة المعلومات الأساسية", "Basic dashboard"),
    "reports_basic": ("التقارير الأساسية", "Basic reports"),
    "assistant_basic": ("المساعد لتسجيل المعاملات والأسئلة الأساسية", "Assistant for recording and basic questions"),
    "ai_advanced": ("تحليل متقدم بالذكاء الاصطناعي", "Advanced AI analysis"),
    "forecasting": ("التحليلات التنبؤية", "Predictive analytics"),
    "recommendations": ("التوصيات الاستباقية", "Proactive recommendations"),
    "reports_advanced": ("التقارير المتقدمة (PDF)", "Advanced reports (PDF)"),
    "smart_pricing": ("التسعير الذكي", "Smart pricing"),
    "passport": ("الجواز المالي", "Financial passport"),
    "analytics_extended": ("التحليلات الموسّعة (مؤشر الصحة)", "Extended analytics (health indicator)"),
    "org_access": ("وصول مؤسسي مصرّح به", "Authorized organizational access"),
    "econ_analytics": ("تحليلات اقتصادية مجمّعة", "Aggregated economic analytics"),
    "institutional_reports": ("تقارير مؤسسية", "Institutional reporting"),
    "org_management": ("إدارة المؤسسة", "Organization management"),
    "licenses": ("تراخيص مؤسسية قابلة للتهيئة", "Configurable institutional licences"),
}


def plan_required(feature: str) -> AppError:
    ar, en = FEATURE_LABELS.get(feature, (feature, feature))
    return AppError(402, "plan_required", f"«{ar}» متاحة في الخطة الاحترافية",
                    f"“{en}” is available on the Professional plan", {"feature": feature, "plan": "professional"})


def _now() -> datetime:
    return datetime.now(UTC)


def subscription_state(sub: Subscription | None, now: datetime | None = None) -> tuple[str, str]:
    """(effective plan code, state) where state is active | trial | trial_ended | cancelled | expired | none."""
    now = now or _now()
    if sub is None:
        return "free", "none"
    if sub.status == "trial":
        if sub.trial_ends_at and sub.trial_ends_at <= now:
            return "free", "trial_ended"
        return sub.plan_code, "trial"
    if sub.status == "active":
        # Institutional licences are granted for a fixed term by an administrator: they end at period end.
        # Business subscriptions in demonstration mode renew implicitly (no payments exist to fail).
        if sub.organization_id is not None and sub.current_period_end and sub.current_period_end <= now:
            return "free", "expired"
        return sub.plan_code, "active"
    if sub.status == "cancelled" and sub.current_period_end and sub.current_period_end > now:
        return sub.plan_code, "cancelled"   # paid-through period continues
    return "free", sub.status


async def business_subscription(db: AsyncSession, business_id: uuid.UUID) -> Subscription | None:
    return (await db.execute(select(Subscription).where(Subscription.business_id == business_id))).scalar_one_or_none()


async def business_features(db: AsyncSession, business_id: uuid.UUID) -> tuple[str, set[str]]:
    code, _ = subscription_state(await business_subscription(db, business_id))
    feats = (await db.execute(select(Plan.features).where(Plan.code == code))).scalar_one_or_none() or []
    return code, set(feats)


async def has_feature(ctx: Ctx, feature: str) -> bool:
    _, feats = await business_features(ctx.db, ctx.business_id)
    return feature in feats


def require_feature(feature: str):
    async def _dep(ctx: Ctx = Depends(business_ctx)) -> Ctx:
        if not await has_feature(ctx, feature):
            raise plan_required(feature)
        return ctx
    return _dep


async def start_trial(db: AsyncSession, business_id: uuid.UUID, *, is_demo: bool) -> None:
    """New businesses start on a Professional trial (demo businesses: a demonstration Professional plan)."""
    days = await setting(db, "trial_days")
    now = _now()
    if is_demo:
        db.add(Subscription(business_id=business_id, plan_code="professional", cycle="monthly", status="active",
                            price_baisa=0, demo_mode=True, current_period_end=now + timedelta(days=30)))
    elif days > 0:
        db.add(Subscription(business_id=business_id, plan_code="professional", cycle="monthly", status="trial",
                            price_baisa=0, demo_mode=True, trial_ends_at=now + timedelta(days=days),
                            current_period_end=now + timedelta(days=days)))
    else:
        db.add(Subscription(business_id=business_id, plan_code="free", cycle="monthly", status="active",
                            price_baisa=0, demo_mode=True))


async def org_license(db: AsyncSession, organization_id: uuid.UUID | None) -> dict:
    """Institutional licence state of an organization (RLS: members of that organization or staff)."""
    if organization_id is None:
        return {"active": False, "reason": "no_organization", "features": [], "seats": 0}
    sub = (await db.execute(select(Subscription).where(Subscription.organization_id == organization_id))
           ).scalar_one_or_none()
    code, state = subscription_state(sub)
    if code != "institutional" or sub is None:
        return {"active": False, "reason": "no_license", "features": [], "seats": 0}
    return {"active": True, "reason": state, "features": list(sub.license_features or []), "seats": sub.seats,
            "cycle": sub.cycle, "current_period_end": sub.current_period_end.isoformat() if sub.current_period_end else None,
            "demo_mode": sub.demo_mode}


def license_required() -> AppError:
    return AppError(403, "license_required", "لا يوجد ترخيص مؤسسي فعّال لجهتك",
                    "Your organization has no active institutional licence")
