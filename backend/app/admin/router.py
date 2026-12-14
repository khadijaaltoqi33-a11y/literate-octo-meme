"""System administrator portal.

Authorization: every route declares one permission; `ROLE_PERMISSIONS` maps the two staff roles to permissions
(`admin` = everything, `support` = read-only). A denied attempt is audited as a security event. EVERY admin request
is audited (reads as `admin.viewed` with the area, changes with their own action and before/after values).
Administrators never see ledger rows or financial figures of a business: business data is limited to metadata and
counts returned by SECURITY DEFINER functions (migration 0006).
"""

from __future__ import annotations

import time
import uuid
from datetime import UTC, datetime, timedelta
from typing import Literal

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, literal_column, or_, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai import providers, speech
from app.audit.service import audit
from app.auth.deps import get_current_user
from app.core.config import get_settings
from app.core.db import get_db
from app.core.errors import AppError
from app.core.money import parse_omr
from app.core.text import contains_pattern, like_escape
from app.models import (
    AppSetting,
    AuditLog,
    Business,
    FeatureFlag,
    FeedbackReview,
    JobRun,
    Organization,
    Plan,
    RefreshToken,
    Subscription,
    User,
)
from app.models.enums import ORG_TYPES, PLATFORM_ROLES
from app.platform.config import SETTING_DEFAULTS, SETTING_RANGES
from app.platform.plans import FEATURE_LABELS, org_license, subscription_state

router = APIRouter(prefix="/api/v1/admin", tags=["admin"])

READ = ["overview.read", "users.read", "businesses.read", "orgs.read", "subscriptions.read", "ai.read",
        "health.read", "audit.read", "security.read", "feedback.read", "flags.read", "settings.read",
        "permissions.read"]
MANAGE = ["users.manage", "businesses.manage", "orgs.manage", "subscriptions.manage", "plans.manage",
          "feedback.manage", "flags.manage", "settings.manage"]
ROLE_PERMISSIONS: dict[str, list[str]] = {"admin": READ + MANAGE, "support": list(READ)}
PORTAL_MATRIX = {
    "owner": ["own_business_records", "own_reports", "own_passport", "share_with_consent", "revoke_consent"],
    "financier": ["shared_profiles_of_own_org_only", "shared_pdf_downloads", "information_requests"],
    "econ_analyst": ["aggregates_k_ge_5_only", "institutional_csv_report"],
    "support": ["read_only_administration"],
    "admin": ["administration", "no_ledger_access"],
}
LICENSE_FEATURES = ("org_access", "econ_analytics", "institutional_reports", "org_management", "licenses")


class ACtx:
    def __init__(self, db: AsyncSession, user: User, request: Request, perm: str):
        self.db, self.user, self.request, self.perm = db, user, request, perm

    @property
    def can_manage(self) -> bool:
        return all(p in ROLE_PERMISSIONS.get(self.user.role, []) for p in MANAGE)

    async def log(self, action: str, **kw) -> None:
        await audit(self.db, action, request=self.request, actor_user_id=self.user.id, **kw)


def perm(p: str):
    async def _dep(request: Request, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)) -> ACtx:
        if p not in ROLE_PERMISSIONS.get(user.role, []):
            await audit(db, "security.admin_forbidden", request=request, actor_user_id=user.id, target_type="route",
                        target_id=request.url.path[:64], meta={"role": user.role, "permission": p})
            await db.commit()
            raise AppError(403, "forbidden", "ليست لديك صلاحية لهذا الإجراء", "You do not have permission",
                           {"permission": p})
        a = ACtx(db, user, request, p)
        if p.endswith(".read"):
            await a.log("admin.viewed", target_type="admin_area", target_id=p.split(".")[0])
            await db.commit()
        return a
    return _dep


def _iso(d: datetime | None) -> str | None:
    return d.isoformat() if d else None


def _mask(email: str | None, full: bool) -> str | None:
    if email is None or full:
        return email
    local, _, dom = email.partition("@")
    return f"{local[:2]}***@{dom}"


# ============================================================================================ overview / health
@router.get("/me")
async def me(a: ACtx = Depends(perm("overview.read"))) -> dict:
    return {"role": a.user.role, "permissions": ROLE_PERMISSIONS[a.user.role], "can_manage": a.can_manage}


@router.get("/overview")
async def overview(a: ACtx = Depends(perm("overview.read"))) -> dict:
    stats = (await a.db.execute(text("SELECT admin_platform_stats()"))).scalar_one()
    return {"stats": stats, "health": await _health(a.db), "permissions": ROLE_PERMISSIONS[a.user.role],
            "can_manage": a.can_manage}


async def _health(db: AsyncSession) -> dict:
    t0 = time.monotonic()
    await db.execute(text("SELECT 1"))
    latency = round((time.monotonic() - t0) * 1000, 1)
    mig = (await db.execute(text("SELECT version_num FROM alembic_version"))).scalar_one_or_none()
    size = (await db.execute(text("SELECT pg_database_size(current_database())"))).scalar_one()
    runs = (await db.execute(select(JobRun).order_by(JobRun.started_at.desc()).limit(8))).scalars().all()
    s = get_settings()
    return {"database": "ok", "db_latency_ms": latency, "migration": mig, "db_size_mb": round(size / 1_048_576, 1),
            "app_env": s.app_env, "scheduler_enabled": s.scheduler_enabled, "cookie_secure": s.cookie_secure,
            "jobs": [{"job": r.job_name, "run_key": r.run_key, "status": r.status, "started_at": _iso(r.started_at),
                      "finished_at": _iso(r.finished_at), "businesses": r.businesses} for r in runs],
            "checked_at": datetime.now(UTC).isoformat()}


@router.get("/health")
async def health(a: ACtx = Depends(perm("health.read"))) -> dict:
    return await _health(a.db)


@router.get("/permissions")
async def permissions(a: ACtx = Depends(perm("permissions.read"))) -> dict:  # noqa: ARG001
    return {"roles": ROLE_PERMISSIONS, "all_permissions": READ + MANAGE, "portal_matrix": PORTAL_MATRIX,
            "platform_roles": list(PLATFORM_ROLES)}


# ============================================================================================ users
@router.get("/users")
async def users(q: str = "", role: str | None = None, status: str | None = None,
                limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0),
                a: ACtx = Depends(perm("users.read"))) -> dict:
    stmt = select(User, Organization.name_ar, Organization.name_en).outerjoin(
        Organization, Organization.id == User.organization_id)
    if q:
        stmt = stmt.where(or_(User.email.ilike(contains_pattern(q), escape="\\"),
                                 User.full_name.ilike(contains_pattern(q), escape="\\")))
    if role:
        stmt = stmt.where(User.role == role)
    if status:
        stmt = stmt.where(User.status == status)
    total = (await a.db.execute(select(func.count()).select_from(stmt.subquery()))).scalar_one()
    rows = (await a.db.execute(stmt.order_by(User.created_at.desc()).limit(limit).offset(offset))).all()
    full = a.user.role == "admin"
    return {"total": total, "items": [{
        "id": str(u.id), "email": _mask(u.email, full), "phone": u.phone if full else (u.phone and u.phone[:4] + "****"),
        "full_name": u.full_name, "role": u.role, "status": u.status, "is_demo": u.is_demo,
        "organization": {"id": str(u.organization_id), "name": {"ar": ar, "en": en}} if u.organization_id else None,
        "last_login_at": _iso(u.last_login_at), "created_at": _iso(u.created_at),
        "locked": bool(u.locked_until and u.locked_until > datetime.now(UTC)), "failed_logins": u.failed_login_count}
        for u, ar, en in rows]}


class UserPatch(BaseModel):
    status: Literal["active", "suspended"] | None = None
    role: Literal[PLATFORM_ROLES] | None = None  # type: ignore[valid-type]
    organization_id: uuid.UUID | None = None
    unlock: bool = False


@router.patch("/users/{user_id}")
async def patch_user(user_id: uuid.UUID, data: UserPatch, a: ACtx = Depends(perm("users.manage"))) -> dict:
    if user_id == a.user.id:
        raise AppError(409, "cannot_modify_self", "لا يمكنك تعديل حسابك من لوحة الإدارة",
                       "You cannot modify your own account")
    u = await a.db.get(User, user_id)
    if u is None:
        raise AppError(404, "user_not_found", "المستخدم غير موجود", "User not found")
    before = {"status": u.status, "role": u.role, "organization_id": str(u.organization_id) if u.organization_id else None}
    if data.role and data.role != u.role:
        if u.role == "admin":
            admins = (await a.db.execute(select(func.count()).where(User.role == "admin", User.status == "active"))
                      ).scalar_one()
            if admins <= 1:
                raise AppError(409, "last_admin", "لا يمكن إزالة آخر مدير", "Cannot remove the last administrator")
        need = {"financier": "financier", "econ_analyst": "economic_dev"}.get(data.role)
        if need:
            org = await a.db.get(Organization, data.organization_id) if data.organization_id else None
            if org is None or org.type != need:
                raise AppError(422, "organization_required", "هذا الدور يتطلب جهة من النوع المناسب",
                               "This role requires an organization of the matching type")
            u.organization_id = org.id
        else:
            u.organization_id = None
        u.role = data.role
    if data.status and data.status != u.status:
        u.status = data.status
        if data.status == "suspended":   # end all sessions
            await a.db.execute(update(RefreshToken).where(RefreshToken.user_id == u.id, RefreshToken.revoked_at.is_(None))
                               .values(revoked_at=datetime.now(UTC)))
    if data.unlock:
        u.locked_until, u.failed_login_count = None, 0
    after = {"status": u.status, "role": u.role, "organization_id": str(u.organization_id) if u.organization_id else None,
             "unlocked": data.unlock}
    await a.log("admin.user_updated", target_type="user", target_id=str(u.id), meta={"before": before, "after": after})
    await a.db.commit()
    return {"id": str(u.id)} | after


# ============================================================================================ businesses
@router.get("/businesses")
async def businesses(q: str = "", a: ACtx = Depends(perm("businesses.read"))) -> dict:
    stmt = select(Business).order_by(Business.created_at.desc())
    if q:
        stmt = stmt.where(Business.name.ilike(contains_pattern(q), escape="\\"))
    rows = (await a.db.execute(stmt.limit(300))).scalars().all()
    counts = {r.business_id: r for r in (await a.db.execute(text("SELECT * FROM admin_business_counts()"))).all()}
    subs = {s.business_id: s for s in (await a.db.execute(select(Subscription).where(
        Subscription.business_id.is_not(None)))).scalars().all()}
    out = []
    for b in rows:
        c = counts.get(b.id)
        code, state = subscription_state(subs.get(b.id))
        out.append({"id": str(b.id), "name": b.name, "category": b.category, "wilayat": b.wilayat, "status": b.status,
                    "is_demo": b.is_demo, "created_at": _iso(b.created_at), "members": c.members if c else 0,
                    "transactions": c.transactions if c else 0,
                    "last_activity": c.last_activity.isoformat() if c and c.last_activity else None,
                    "plan": code, "plan_state": state})
    return {"items": out, "note": "metadata_and_counts_only"}


class BusinessPatch(BaseModel):
    status: Literal["active", "suspended"]
    reason: str = Field("", max_length=200)


@router.patch("/businesses/{business_id}")
async def patch_business(business_id: uuid.UUID, data: BusinessPatch,
                         a: ACtx = Depends(perm("businesses.manage"))) -> dict:
    b = await a.db.get(Business, business_id)
    if b is None:
        raise AppError(404, "business_not_found", "المشروع غير موجود", "Business not found")
    before = b.status
    b.status = data.status
    await a.log("admin.business_status", business_id=b.id, target_type="business", target_id=str(b.id),
                meta={"before": before, "after": data.status, "reason": data.reason})
    await a.db.commit()
    return {"id": str(b.id), "status": b.status}


# ============================================================================================ organizations & licences
@router.get("/organizations")
async def organizations(a: ACtx = Depends(perm("orgs.read"))) -> dict:
    orgs = (await a.db.execute(select(Organization).order_by(Organization.created_at))).scalars().all()
    members = dict((await a.db.execute(select(User.organization_id, func.count()).where(
        User.organization_id.is_not(None)).group_by(User.organization_id))).all())
    return {"items": [{"id": str(o.id), "name": {"ar": o.name_ar, "en": o.name_en}, "type": o.type, "is_demo": o.is_demo,
                       "members": members.get(o.id, 0), "license": await org_license(a.db, o.id)} for o in orgs],
            "license_features": list(LICENSE_FEATURES)}


class OrgIn(BaseModel):
    name_ar: str = Field(min_length=2, max_length=160)
    name_en: str = Field(min_length=2, max_length=160)
    type: Literal[ORG_TYPES]  # type: ignore[valid-type]


@router.post("/organizations", status_code=201)
async def create_org(data: OrgIn, a: ACtx = Depends(perm("orgs.manage"))) -> dict:
    o = Organization(name_ar=data.name_ar.strip(), name_en=data.name_en.strip(), type=data.type, is_demo=False)
    a.db.add(o)
    await a.db.flush()
    await a.log("admin.org_created", target_type="organization", target_id=str(o.id), meta={"type": data.type})
    await a.db.commit()
    return {"id": str(o.id)}


class LicenseIn(BaseModel):
    active: bool
    seats: int = Field(5, ge=1, le=500)
    cycle: Literal["monthly", "annual"] = "annual"
    features: list[Literal[LICENSE_FEATURES]] = Field(default_factory=list)  # type: ignore[valid-type]
    days: int = Field(365, ge=1, le=1100)


@router.put("/organizations/{org_id}/license")
async def set_license(org_id: uuid.UUID, data: LicenseIn, a: ACtx = Depends(perm("orgs.manage"))) -> dict:
    o = await a.db.get(Organization, org_id)
    if o is None:
        raise AppError(404, "organization_not_found", "الجهة غير موجودة", "Organization not found")
    sub = (await a.db.execute(select(Subscription).where(Subscription.organization_id == org_id))).scalar_one_or_none()
    before = None if sub is None else {"status": sub.status, "features": sub.license_features, "seats": sub.seats}
    now = datetime.now(UTC)
    plan = await a.db.get(Plan, "institutional")
    assert plan is not None
    if sub is None:
        sub = Subscription(organization_id=org_id, plan_code="institutional")
        a.db.add(sub)
    sub.status = "active" if data.active else "cancelled"
    sub.cycle, sub.seats, sub.license_features, sub.demo_mode = data.cycle, data.seats, list(data.features), True
    sub.current_period_end = now + timedelta(days=data.days) if data.active else now
    sub.price_baisa = plan.monthly_price_baisa if data.cycle == "monthly" else plan.annual_price_baisa
    sub.updated_by = a.user.id
    await a.log("admin.license_updated", target_type="organization", target_id=str(org_id),
                meta={"before": before, "after": {"status": sub.status, "features": list(data.features),
                                                  "seats": data.seats, "days": data.days}})
    await a.db.commit()
    return {"id": str(org_id), "license": await org_license(a.db, org_id)}


# ============================================================================================ plans & subscriptions
@router.get("/subscriptions")
async def subscriptions(a: ACtx = Depends(perm("subscriptions.read"))) -> dict:
    plans = (await a.db.execute(select(Plan).order_by(Plan.sort))).scalars().all()
    rows = (await a.db.execute(select(Subscription, Business.name).join(Business, Business.id == Subscription.business_id)
                               .order_by(Business.name))).all()
    return {"plans": [{"code": p.code, "tier": p.tier, "audience": p.audience, "name": {"ar": p.name_ar, "en": p.name_en},
                       "monthly_price_baisa": p.monthly_price_baisa, "annual_price_baisa": p.annual_price_baisa,
                       "prices_illustrative": p.prices_illustrative, "features": p.features} for p in plans],
            "feature_labels": {k: {"ar": v[0], "en": v[1]} for k, v in FEATURE_LABELS.items()},
            "items": [{"business_id": str(s.business_id), "business": name, "plan_code": s.plan_code,
                       "effective_plan": subscription_state(s)[0], "state": subscription_state(s)[1], "cycle": s.cycle,
                       "status": s.status, "price_baisa": s.price_baisa, "trial_ends_at": _iso(s.trial_ends_at),
                       "current_period_end": _iso(s.current_period_end), "demo_mode": s.demo_mode} for s, name in rows],
            "payments": "demo_mode"}


class PlanPatch(BaseModel):
    monthly_price: str = Field(max_length=20)
    annual_price: str = Field(max_length=20)


@router.patch("/plans/{code}")
async def patch_plan(code: str, data: PlanPatch, a: ACtx = Depends(perm("plans.manage"))) -> dict:
    p = await a.db.get(Plan, code)
    if p is None:
        raise AppError(404, "plan_not_found", "الخطة غير موجودة", "Plan not found")
    m, y = parse_omr(data.monthly_price), parse_omr(data.annual_price)
    if m < 0 or y < 0 or (p.tier == "free" and (m or y)):
        raise AppError(422, "invalid_price", "سعر غير صالح", "Invalid price")
    before = {"monthly": p.monthly_price_baisa, "annual": p.annual_price_baisa}
    p.monthly_price_baisa, p.annual_price_baisa, p.updated_at = m, y, datetime.now(UTC)
    await a.log("admin.plan_prices", target_type="plan", target_id=code,
                meta={"before": before, "after": {"monthly": m, "annual": y}, "illustrative": True})
    await a.db.commit()
    return {"code": code, "monthly_price_baisa": m, "annual_price_baisa": y}


class SubPatch(BaseModel):
    plan_code: Literal["free", "professional"]
    status: Literal["trial", "active", "cancelled", "expired"]
    days: int = Field(30, ge=1, le=1100)


@router.patch("/subscriptions/{business_id}")
async def patch_sub(business_id: uuid.UUID, data: SubPatch, a: ACtx = Depends(perm("subscriptions.manage"))) -> dict:
    sub = (await a.db.execute(select(Subscription).where(Subscription.business_id == business_id))).scalar_one_or_none()
    if sub is None:
        if (await a.db.get(Business, business_id)) is None:
            raise AppError(404, "business_not_found", "المشروع غير موجود", "Business not found")
        sub = Subscription(business_id=business_id, plan_code=data.plan_code)
        a.db.add(sub)
    before = {"plan": sub.plan_code, "status": sub.status}
    now = datetime.now(UTC)
    sub.plan_code, sub.status, sub.demo_mode, sub.updated_by = data.plan_code, data.status, True, a.user.id
    sub.current_period_end = now + timedelta(days=data.days) if data.status in ("trial", "active") else now
    sub.trial_ends_at = now + timedelta(days=data.days) if data.status == "trial" else None
    await a.log("admin.subscription_updated", business_id=business_id, target_type="subscription",
                target_id=str(business_id), meta={"before": before, "after": {"plan": data.plan_code,
                                                                              "status": data.status, "days": data.days}})
    await a.db.commit()
    code, state = subscription_state(sub)
    return {"business_id": str(business_id), "effective_plan": code, "state": state}


# ============================================================================================ AI usage & models
@router.get("/ai")
async def ai(days: int = Query(30, ge=1, le=365), a: ACtx = Depends(perm("ai.read"))) -> dict:
    usage = (await a.db.execute(text("SELECT admin_ai_usage(:d)"), {"d": days})).scalar_one()
    s = get_settings()
    active = providers.active_provider(s)
    flags = dict((await a.db.execute(select(FeatureFlag.key, FeatureFlag.enabled).where(
        FeatureFlag.key.in_(("ai_llm", "ai_voice"))))).all())
    return {"usage": usage, "models": {
        "mode": "llm" if (active and flags.get("ai_llm")) else "rules", "llm_provider_setting": s.llm_provider,
        "provider_order": s.llm_provider_order, "active_provider": active.name if active else None,
        "active_model": active.model if active else None, "providers": [p.__dict__ for p in providers.describe(s)],
        "stt": speech.stt_status(s), "tts": speech.tts_status(s), "timeout_s": s.llm_timeout_s,
        "chat_rate_limit": s.ai_chat_rate_limit, "voice_rate_limit": s.ai_voice_rate_limit,
        "rules_engine": {"name": "dafter-omani-rules", "version": "1"},
        "flags": flags, "keys_note": "API keys live in server environment variables only and are never shown here."}}


# ============================================================================================ audit & security
@router.get("/audit")
async def audit_log(action: str = "", actor: str = "", since_days: int = Query(30, ge=1, le=365),
                    limit: int = Query(100, ge=1, le=500), offset: int = Query(0, ge=0),
                    a: ACtx = Depends(perm("audit.read"))) -> dict:
    since = datetime.now(UTC) - timedelta(days=since_days)
    stmt = select(AuditLog, User.email, User.role).outerjoin(User, User.id == AuditLog.actor_user_id).where(
        AuditLog.occurred_at >= since)
    if action:
        stmt = stmt.where(AuditLog.action.ilike(f"{like_escape(action[:64])}%", escape="\\"))
    if actor:
        stmt = stmt.where(User.email.ilike(contains_pattern(actor), escape="\\"))
    total = (await a.db.execute(select(func.count()).select_from(stmt.subquery()))).scalar_one()
    rows = (await a.db.execute(stmt.order_by(AuditLog.occurred_at.desc()).limit(limit).offset(offset))).all()
    full = a.user.role == "admin"
    return {"total": total, "items": [{
        "id": str(r.id), "occurred_at": _iso(r.occurred_at), "action": r.action, "actor": _mask(email, full),
        "actor_role": role, "actor_type": r.actor_type, "business_id": str(r.business_id) if r.business_id else None,
        "target_type": r.target_type, "target_id": r.target_id, "meta": r.meta, "request_id": r.request_id}
        for r, email, role in rows]}


SEVERITY = {"security.refresh_token_reuse": "critical", "security.account_locked": "serious",
            "security.admin_forbidden": "warning", "security.forbidden_role": "warning",
            "security.share_access_denied": "info", "auth.login_blocked": "warning"}
TITLES = {
    "security.refresh_token_reuse": ("إعادة استخدام رمز جلسة (احتمال سرقة جلسة)", "Session token reuse (possible theft)"),
    "security.account_locked": ("قفل حساب بعد محاولات دخول فاشلة", "Account locked after failed logins"),
    "security.admin_forbidden": ("محاولة إجراء إداري بلا صلاحية", "Unauthorized administrative attempt"),
    "security.forbidden_role": ("محاولة دخول بوابة لدور آخر", "Attempt to access another role's portal"),
    "security.share_access_denied": ("محاولة وصول لمشاركة ملغاة أو منتهية", "Access attempt to a revoked/expired share"),
    "auth.login_blocked": ("محاولة دخول لحساب مقفل", "Login attempt on a locked account"),
    "brute_force": ("محاولات دخول فاشلة متكررة من نفس المصدر", "Repeated failed logins from one source"),
}


@router.get("/security")
async def security(days: int = Query(7, ge=1, le=90), a: ACtx = Depends(perm("security.read"))) -> dict:
    since = datetime.now(UTC) - timedelta(days=days)
    full = a.user.role == "admin"
    rows = (await a.db.execute(
        select(AuditLog.action, AuditLog.actor_user_id, User.email, func.count(), func.min(AuditLog.occurred_at),
               func.max(AuditLog.occurred_at))
        .outerjoin(User, User.id == AuditLog.actor_user_id)
        .where(AuditLog.occurred_at >= since, AuditLog.action.in_(list(SEVERITY)))
        .group_by(AuditLog.action, AuditLog.actor_user_id, User.email))).all()
    alerts = [{"kind": act, "severity": SEVERITY[act], "title": {"ar": TITLES[act][0], "en": TITLES[act][1]},
               "count": n, "actor": _mask(email, full), "first_at": _iso(f), "last_at": _iso(last)}
              for act, _uid, email, n, f, last in rows]
    hour_col = func.date_trunc(literal_column("'hour'"), AuditLog.occurred_at)
    bursts = (await a.db.execute(
        select(AuditLog.ip_hash, hour_col, func.count())
        .where(AuditLog.occurred_at >= since, AuditLog.action == "auth.login_failed", AuditLog.ip_hash.is_not(None))
        .group_by(AuditLog.ip_hash, hour_col)
        .having(func.count() >= 5))).all()
    alerts += [{"kind": "brute_force", "severity": "serious", "title": {"ar": TITLES["brute_force"][0],
                                                                         "en": TITLES["brute_force"][1]},
                "count": n, "actor": f"ip:{(ip or '')[:8]}…", "first_at": _iso(hour), "last_at": _iso(hour)}
               for ip, hour, n in bursts]
    order = {"critical": 0, "serious": 1, "warning": 2, "info": 3}
    alerts.sort(key=lambda x: x["last_at"] or "", reverse=True)   # newest first within each severity
    alerts.sort(key=lambda x: order[x["severity"]])
    failed = (await a.db.execute(select(func.count()).where(AuditLog.occurred_at >= since,
                                                           AuditLog.action == "auth.login_failed"))).scalar_one()
    return {"days": days, "alerts": alerts, "summary": {"failed_logins": failed,
                                                       "by_severity": {s: sum(1 for x in alerts if x["severity"] == s)
                                                                       for s in order}}}


# ============================================================================================ feedback
@router.get("/feedback")
async def feedback(a: ACtx = Depends(perm("feedback.read"))) -> dict:
    rows = (await a.db.execute(text("SELECT * FROM admin_feedback(300)"))).mappings().all()
    agg: dict[str, dict] = {}
    for r in rows:
        x = agg.setdefault(r["code"], {"code": r["code"], "useful": 0, "not_useful": 0, "reasons": {}})
        x["useful" if r["feedback"] == "useful" else "not_useful"] += 1
        if r["reason"]:
            x["reasons"][r["reason"]] = x["reasons"].get(r["reason"], 0) + 1
    return {"items": [{k: (v.isoformat() if isinstance(v, datetime) else str(v) if isinstance(v, uuid.UUID) else v)
                       for k, v in r.items()} for r in rows],
            "by_code": sorted(agg.values(), key=lambda x: -(x["useful"] + x["not_useful"])),
            "note": "no_business_identity"}


class ReviewIn(BaseModel):
    note: str = Field("", max_length=300)


@router.post("/feedback/{rec_id}/review")
async def review(rec_id: uuid.UUID, data: ReviewIn, a: ACtx = Depends(perm("feedback.manage"))) -> dict:
    fr = await a.db.get(FeedbackReview, rec_id)
    if fr is None:
        fr = FeedbackReview(recommendation_id=rec_id)
        a.db.add(fr)
    fr.reviewed_by, fr.reviewed_at, fr.note = a.user.id, datetime.now(UTC), data.note
    await a.log("admin.feedback_reviewed", target_type="recommendation", target_id=str(rec_id))
    await a.db.commit()
    return {"recommendation_id": str(rec_id), "reviewed": True}


# ============================================================================================ flags & settings
@router.get("/flags")
async def flags(a: ACtx = Depends(perm("flags.read"))) -> dict:
    rows = (await a.db.execute(select(FeatureFlag).order_by(FeatureFlag.key))).scalars().all()
    return {"items": [{"key": f.key, "enabled": f.enabled, "description": {"ar": f.description_ar, "en": f.description_en},
                       "updated_at": _iso(f.updated_at)} for f in rows]}


class FlagIn(BaseModel):
    enabled: bool


@router.patch("/flags/{key}")
async def patch_flag(key: str, data: FlagIn, a: ACtx = Depends(perm("flags.manage"))) -> dict:
    f = await a.db.get(FeatureFlag, key)
    if f is None:
        raise AppError(404, "flag_not_found", "المفتاح غير موجود", "Flag not found")
    before = f.enabled
    f.enabled, f.updated_at, f.updated_by = data.enabled, datetime.now(UTC), a.user.id
    await a.log("admin.flag_changed", target_type="feature_flag", target_id=key,
                meta={"before": before, "after": data.enabled})
    await a.db.commit()
    return {"key": key, "enabled": f.enabled}


@router.get("/settings")
async def settings_(a: ACtx = Depends(perm("settings.read"))) -> dict:
    rows = {s.key: s for s in (await a.db.execute(select(AppSetting))).scalars().all()}
    return {"items": [{"key": k, "value": int((rows[k].value if k in rows else {}).get("v", d)), "default": d,
                       "min": SETTING_RANGES[k][0], "max": SETTING_RANGES[k][1],
                       "updated_at": _iso(rows[k].updated_at) if k in rows else None}
                      for k, d in SETTING_DEFAULTS.items()]}


class SettingIn(BaseModel):
    value: int


@router.patch("/settings/{key}")
async def patch_setting(key: str, data: SettingIn, a: ACtx = Depends(perm("settings.manage"))) -> dict:
    if key not in SETTING_RANGES:
        raise AppError(404, "setting_not_found", "الإعداد غير موجود", "Setting not found")
    lo, hi = SETTING_RANGES[key]
    if not lo <= data.value <= hi:
        raise AppError(422, "invalid_setting", f"القيمة يجب أن تكون بين {lo} و{hi}", f"Value must be between {lo} and {hi}",
                       {"min": lo, "max": hi})
    s = await a.db.get(AppSetting, key)
    before = s.value.get("v") if s else None
    if s is None:
        s = AppSetting(key=key, value={"v": data.value})
        a.db.add(s)
    s.value, s.updated_at, s.updated_by = {"v": data.value}, datetime.now(UTC), a.user.id
    await a.log("admin.setting_changed", target_type="app_setting", target_id=key,
                meta={"before": before, "after": data.value})
    await a.db.commit()
    return {"key": key, "value": data.value}
