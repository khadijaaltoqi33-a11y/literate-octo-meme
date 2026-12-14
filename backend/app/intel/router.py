"""Advanced intelligence API (Phase 4): forecasts, health indicator, recommendations, notifications, settings.

All routes are scoped to /businesses/{business_id}/intel and go through `business_ctx` (membership + RLS tenant).
Nothing here moves money, changes prices, shares data or writes transactions.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Literal

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select, update

from app.audit.service import audit
from app.core.errors import AppError
from app.core.ratelimit import limiter
from app.finance.deps import Ctx, business_ctx
from app.intel import monitor, service
from app.models import MonitorSettings, Notification, Recommendation
from app.models.intel import FEEDBACK_REASONS, REC_KINDS, REC_SEVERITIES
from app.platform.plans import require_feature

RECS = require_feature("recommendations")

router = APIRouter(prefix="/api/v1/businesses/{business_id}/intel", tags=["intelligence"])
NOT_FOUND = AppError(404, "recommendation_not_found", "التنبيه غير موجود", "Recommendation not found")


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class StatusIn(Strict):
    status: Literal["seen", "done", "dismissed", "new"]


class FeedbackIn(Strict):
    useful: bool
    reason: Literal[FEEDBACK_REASONS] | None = None  # type: ignore[valid-type]
    note: str | None = Field(None, max_length=300)


class SettingsIn(Strict):
    low_cash_baisa: int = Field(ge=0, le=10_000_000_000)
    expense_increase_pct: int = Field(ge=5, le=500)
    receivable_days: int = Field(ge=7, le=365)
    weekly_summary: bool
    monthly_report: bool
    notify_min_severity: Literal[REC_SEVERITIES]  # type: ignore[valid-type]


def rec_out(r: Recommendation) -> dict:
    return {"id": str(r.id), "code": r.code, "kind": r.kind, "severity": r.severity, "subject_key": r.subject_key,
            "period_key": r.period_key, "text": r.text, "evidence": r.evidence, "impact": r.impact,
            "confidence": r.confidence, "confidence_reason": r.confidence_reason, "action": r.action,
            "status": r.status, "feedback": r.feedback, "feedback_reason": r.feedback_reason,
            "source": r.source, "created_at": r.created_at.isoformat(), "updated_at": r.updated_at.isoformat()}


def settings_out(s: MonitorSettings) -> dict:
    return {"low_cash_baisa": s.low_cash_baisa, "expense_increase_pct": s.expense_increase_pct,
            "receivable_days": s.receivable_days, "weekly_summary": s.weekly_summary, "monthly_report": s.monthly_report,
            "notify_min_severity": s.notify_min_severity,
            "last_run_at": s.last_run_at.isoformat() if s.last_run_at else None}


# ------------------------------------------------------------------------------------------ forecast / health
@router.get("/forecast")
@limiter.limit("30/minute")
async def forecast(request: Request, horizon: int = Query(6), ctx: Ctx = Depends(require_feature("forecasting"))) -> dict:  # noqa: ARG001
    if horizon not in service.HORIZONS:
        raise AppError(422, "invalid_horizon", "مدة التوقع يجب أن تكون 3 أو 6 أو 12 شهراً",
                       "Horizon must be 3, 6 or 12 months")
    out = await service.forecast_overview(ctx, horizon)
    await ctx.db.commit()
    return out


@router.get("/health")
@limiter.limit("30/minute")
async def health(request: Request, ctx: Ctx = Depends(require_feature("analytics_extended"))) -> dict:  # noqa: ARG001
    out = await service.health_overview(ctx)
    await ctx.db.commit()
    return out


# ------------------------------------------------------------------------------------------ recommendations
@router.get("/recommendations")
async def recommendations(status: Literal["active", "dismissed", "done", "resolved", "all"] = Query("active"),
                          kind: Literal[REC_KINDS] | None = Query(None),  # type: ignore[valid-type]
                          limit: int = Query(50, ge=1, le=200), ctx: Ctx = Depends(RECS)) -> dict:
    q = select(Recommendation).where(Recommendation.business_id == ctx.business_id)
    if status == "active":
        q = q.where(Recommendation.status.in_(("new", "seen")))
    elif status != "all":
        q = q.where(Recommendation.status == status)
    if kind:
        q = q.where(Recommendation.kind == kind)
    sev = func.array_position(["critical", "serious", "warning", "info"], Recommendation.severity)
    rows = (await ctx.db.execute(q.order_by(sev, Recommendation.created_at.desc()).limit(limit))).scalars().all()
    counts = dict((await ctx.db.execute(
        select(Recommendation.status, func.count()).where(Recommendation.business_id == ctx.business_id)
        .group_by(Recommendation.status))).all())
    st = await service.get_settings(ctx)
    await ctx.db.commit()
    return {"items": [rec_out(r) for r in rows], "counts": counts,
            "last_run_at": st.last_run_at.isoformat() if st.last_run_at else None}


async def _rec(ctx: Ctx, rec_id: uuid.UUID) -> Recommendation:
    r = (await ctx.db.execute(select(Recommendation).where(
        Recommendation.id == rec_id, Recommendation.business_id == ctx.business_id).with_for_update())).scalar_one_or_none()
    if r is None:
        raise NOT_FOUND
    return r


@router.post("/recommendations/{rec_id}/status")
async def set_status(rec_id: uuid.UUID, data: StatusIn, request: Request, ctx: Ctx = Depends(RECS)) -> dict:
    r = await _rec(ctx, rec_id)
    if r.status == "resolved" and data.status != "seen":
        raise AppError(409, "recommendation_resolved", "هذا التنبيه لم يعد قائماً", "This recommendation no longer applies")
    r.status, r.status_changed_at, r.status_changed_by = data.status, datetime.now(UTC), ctx.user.id
    if data.status in ("seen", "done", "dismissed"):
        await ctx.db.execute(update(Notification).where(
            Notification.recommendation_id == r.id, Notification.user_id == ctx.user.id,
            Notification.read_at.is_(None)).values(read_at=datetime.now(UTC)))
    await audit(ctx.db, f"recommendation.{data.status}", request=request, actor_user_id=ctx.user.id,
                business_id=ctx.business_id, target_type="recommendation", target_id=str(r.id), meta={"code": r.code})
    await ctx.db.commit()
    return rec_out(r)


@router.post("/recommendations/{rec_id}/feedback")
async def feedback(rec_id: uuid.UUID, data: FeedbackIn, request: Request, ctx: Ctx = Depends(RECS)) -> dict:
    r = await _rec(ctx, rec_id)
    r.feedback = "useful" if data.useful else "not_useful"
    r.feedback_reason = None if data.useful else data.reason
    r.feedback_note = data.note or None
    r.feedback_at = datetime.now(UTC)
    await audit(ctx.db, "recommendation.feedback", request=request, actor_user_id=ctx.user.id,
                business_id=ctx.business_id, target_type="recommendation", target_id=str(r.id),
                meta={"code": r.code, "useful": data.useful, "reason": r.feedback_reason})
    await ctx.db.commit()
    return rec_out(r)


@router.post("/monitor/run")
@limiter.limit("6/minute")
async def run_now(request: Request, business_id: uuid.UUID, ctx: Ctx = Depends(RECS)) -> dict:
    """Run the detectors for this business now (same code as the daily job)."""
    stats = await monitor.run_monitor(ctx, source="manual")
    await audit(ctx.db, "monitor.run", request=request, actor_user_id=ctx.user.id, business_id=ctx.business_id,
                meta=stats)
    await ctx.db.commit()
    return stats


@router.get("/feedback/summary")
async def feedback_summary(ctx: Ctx = Depends(RECS)) -> dict:
    rows = (await ctx.db.execute(
        select(Recommendation.code, Recommendation.feedback, func.count())
        .where(Recommendation.business_id == ctx.business_id, Recommendation.feedback.is_not(None))
        .group_by(Recommendation.code, Recommendation.feedback))).all()
    out: dict[str, dict[str, int]] = {}
    for code, fb, n in rows:
        out.setdefault(code, {"useful": 0, "not_useful": 0})[fb] = n
    return {"by_code": out}


# ------------------------------------------------------------------------------------------ settings
@router.get("/settings")
async def get_settings(ctx: Ctx = Depends(RECS)) -> dict:
    s = await service.get_settings(ctx)
    await ctx.db.commit()
    return settings_out(s)


@router.put("/settings")
async def put_settings(data: SettingsIn, request: Request, ctx: Ctx = Depends(RECS)) -> dict:
    s = await service.get_settings(ctx)
    for k, v in data.model_dump().items():
        setattr(s, k, v)
    await audit(ctx.db, "monitor.settings", request=request, actor_user_id=ctx.user.id, business_id=ctx.business_id,
                meta=data.model_dump())
    await ctx.db.commit()
    return settings_out(s)


# ------------------------------------------------------------------------------------------ notifications
@router.get("/notifications")
async def notifications(limit: int = Query(20, ge=1, le=100), ctx: Ctx = Depends(business_ctx)) -> dict:
    base = select(Notification).where(Notification.business_id == ctx.business_id, Notification.user_id == ctx.user.id)
    rows = (await ctx.db.execute(base.order_by(Notification.created_at.desc()).limit(limit))).scalars().all()
    unread = (await ctx.db.execute(select(func.count()).select_from(base.where(Notification.read_at.is_(None))
                                                                     .subquery()))).scalar_one()
    return {"unread": unread, "items": [
        {"id": str(n.id), "type": n.type, "severity": n.severity, "title": n.title, "link": n.link,
         "recommendation_id": str(n.recommendation_id) if n.recommendation_id else None,
         "read": n.read_at is not None, "created_at": n.created_at.isoformat()} for n in rows]}


@router.post("/notifications/{notification_id}/read")
async def read_one(notification_id: uuid.UUID, ctx: Ctx = Depends(business_ctx)) -> dict:
    res = await ctx.db.execute(update(Notification).where(
        Notification.id == notification_id, Notification.user_id == ctx.user.id,
        Notification.business_id == ctx.business_id, Notification.read_at.is_(None)).values(read_at=datetime.now(UTC)))
    await ctx.db.commit()
    return {"updated": res.rowcount}  # type: ignore[attr-defined]


@router.post("/notifications/read-all")
async def read_all(ctx: Ctx = Depends(business_ctx)) -> dict:
    res = await ctx.db.execute(update(Notification).where(
        Notification.user_id == ctx.user.id, Notification.business_id == ctx.business_id,
        Notification.read_at.is_(None)).values(read_at=datetime.now(UTC)))
    await ctx.db.commit()
    return {"updated": res.rowcount}  # type: ignore[attr-defined]
