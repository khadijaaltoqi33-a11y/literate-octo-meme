"""Economic development portal API (role econ_analyst + an active institutional licence with econ_analytics).
Aggregates only; every view and export is audited."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit.service import audit
from app.auth.deps import require_roles
from app.core.db import get_db
from app.core.errors import AppError
from app.core.ratelimit import limiter
from app.econ import service as svc
from app.models import Organization, User
from app.models.econ import CHALLENGES
from app.models.enums import BUSINESS_CATEGORIES, REGION_WILAYATS
from app.platform.config import flag, require_flag, setting
from app.platform.plans import license_required, org_license

router = APIRouter(prefix="/api/v1/economy", tags=["economy"])
Wilayat = Literal[REGION_WILAYATS]  # type: ignore[valid-type]
Sector = Literal[BUSINESS_CATEGORIES]  # type: ignore[valid-type]


class ECtx:
    def __init__(self, db: AsyncSession, user: User, org: Organization, lic: dict, request: Request):
        self.db, self.user, self.org, self.lic, self.request = db, user, org, lic, request


async def econ_ctx(request: Request, user: User = Depends(require_roles("econ_analyst")),
                   db: AsyncSession = Depends(get_db)) -> ECtx:
    await require_flag(db, "econ_dashboard")
    org = await db.get(Organization, user.organization_id) if user.organization_id else None
    if org is None or org.type != "economic_dev":
        raise license_required()
    lic = await org_license(db, org.id)
    if not lic["active"] or "econ_analytics" not in lic["features"]:
        raise license_required()
    return ECtx(db, user, org, lic, request)


@router.get("/meta")
async def meta(e: ECtx = Depends(econ_ctx)) -> dict:
    return {"organization": {"name": {"ar": e.org.name_ar, "en": e.org.name_en}, "is_demo": e.org.is_demo},
            "license": e.lic, "wilayats": list(REGION_WILAYATS), "sectors": list(BUSINESS_CATEGORIES),
            "challenges": list(CHALLENGES), "k": await setting(e.db, "econ_min_group"),
            "sources": ["synthetic"] + (["live"] if await flag(e.db, "econ_live_source") else []),
            "periods": [6, 12, 24]}


async def _overview(e: ECtx, source: str, months: int, wilayat: str | None, sector: str | None) -> dict:
    if months not in (6, 12, 24):
        raise AppError(422, "invalid_period", "فترة غير مدعومة", "Unsupported period")
    if source == "live":
        await require_flag(e.db, "econ_live_source")
    return await svc.overview(e.db, source=source, months=months, wilayat=wilayat, sector=sector)


@router.get("/overview")
@limiter.limit("60/minute")
async def overview(request: Request, source: Literal["synthetic", "live"] = "synthetic", months: int = 12,  # noqa: ARG001
                   wilayat: Wilayat | None = None, sector: Sector | None = None,  # type: ignore[valid-type]
                   e: ECtx = Depends(econ_ctx)) -> dict:
    out = await _overview(e, source, months, wilayat, sector)
    await audit(e.db, "economy.viewed", request=e.request, actor_user_id=e.user.id, target_type="economy",
                meta={"source": source, "months": months, "wilayat": wilayat, "sector": sector,
                      "suppressed_all": out["suppressed_all"]})
    await e.db.commit()
    return out


@router.get("/export.csv")
@limiter.limit("10/minute")
async def export(request: Request, source: Literal["synthetic", "live"] = "synthetic", months: int = 12,  # noqa: ARG001
                 e: ECtx = Depends(econ_ctx)) -> Response:
    if "institutional_reports" not in e.lic["features"]:
        raise license_required()
    out = await _overview(e, source, months, None, None)
    await audit(e.db, "economy.exported", request=e.request, actor_user_id=e.user.id, target_type="economy",
                meta={"source": source, "months": months, "format": "csv"})
    await e.db.commit()
    return Response("\ufeff" + svc.to_csv(out), media_type="text/csv; charset=utf-8", headers={
        "content-disposition": f'attachment; filename="dafter-region-{source}-{out["meta"]["period"]["to"]}.csv"'})


@router.post("/refresh-live")
@limiter.limit("3/minute")
async def refresh(request: Request, e: ECtx = Depends(econ_ctx)) -> dict:  # noqa: ARG001
    at = (await e.db.execute(text("SELECT econ_refresh_live()"))).scalar_one()
    await audit(e.db, "economy.live_refreshed", request=e.request, actor_user_id=e.user.id, target_type="economy")
    await e.db.commit()
    return {"refreshed_at": at.isoformat()}
