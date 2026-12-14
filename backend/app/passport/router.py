"""Financial passport API: owner routes (/businesses/{id}/passport...), the financing partner portal (/financier)
and public document verification (/verify)."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Literal

from fastapi import APIRouter, Depends, File, Query, Request, Response, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit.service import audit
from app.auth.deps import require_roles
from app.core.db import get_db
from app.core.errors import AppError
from app.core.http import client_ip
from app.core.ratelimit import limiter
from app.core.security import hash_ip
from app.finance.deps import Ctx, business_ctx
from app.models import InfoRequest, Organization, Passport, ShareAccess, ShareGrant, User
from app.models.passport import INFO_ITEMS, PASSPORT_SECTIONS
from app.passport import service as svc
from app.passport.signing import code_of, sha256_hex, sha_prefix_from_code, verify
from app.passport.snapshot import PERIODS
from app.platform.config import flag, require_flag, setting
from app.platform.plans import license_required, org_license, require_feature

router = APIRouter(prefix="/api/v1/businesses/{business_id}", tags=["passport"])
financier_router = APIRouter(prefix="/api/v1/financier", tags=["financier"])
verify_router = APIRouter(prefix="/api/v1/verify", tags=["verify"])
PASSPORT = require_feature("passport")


# ============================================================================================ owner
class GenerateIn(BaseModel):
    months: int = 12


class ShareIn(BaseModel):
    organization_id: uuid.UUID
    sections: list[str] = Field(min_length=1, max_length=len(PASSPORT_SECTIONS))
    days: int | None = None
    purpose: str = Field("", max_length=200)


class ShareCreateIn(ShareIn):
    accepted: bool
    preview_digest: str = Field(min_length=64, max_length=64)


class RespondIn(BaseModel):
    status: Literal["answered", "declined"]
    response: str = Field(min_length=1, max_length=2000)


@router.get("/passport")
async def overview(ctx: Ctx = Depends(PASSPORT)) -> dict:
    ps = (await ctx.db.execute(select(Passport).where(Passport.business_id == ctx.business_id)
                               .order_by(Passport.version.desc()).limit(20))).scalars().all()
    return {"passports": [svc.passport_summary(p) for p in ps], "periods": list(PERIODS),
            "sections": list(PASSPORT_SECTIONS), "organizations": await svc.authorized_financiers(ctx),
            "share_default_days": await setting(ctx.db, "share_default_days"),
            "share_max_days": await setting(ctx.db, "share_max_days"),
            "sharing_enabled": await flag(ctx.db, "passport_sharing"), "is_demo": ctx.is_demo}


@router.post("/passport", status_code=201)
async def generate(data: GenerateIn, ctx: Ctx = Depends(PASSPORT)) -> dict:
    if data.months not in PERIODS:
        raise AppError(422, "invalid_period", "فترة غير مدعومة", "Unsupported period", {"allowed": list(PERIODS)})
    p = await svc.generate(ctx, data.months)
    return svc.passport_detail(p)


@router.get("/passport/{passport_id}")
async def detail(passport_id: uuid.UUID, ctx: Ctx = Depends(PASSPORT)) -> dict:
    return svc.passport_detail(await svc.get_passport(ctx, passport_id))


@router.get("/passport/{passport_id}/pdf")
async def pdf(passport_id: uuid.UUID, lang: Literal["ar", "en"] = "ar", ctx: Ctx = Depends(PASSPORT)) -> Response:
    data, p = await svc.passport_pdf(ctx, passport_id, lang)
    return Response(data, media_type="application/pdf", headers={
        "content-disposition": f'attachment; filename="dafter-passport-v{p.version}-{lang}.pdf"'})


@router.post("/passport/{passport_id}/share/preview")
async def share_preview(passport_id: uuid.UUID, data: ShareIn, ctx: Ctx = Depends(PASSPORT)) -> dict:
    return await svc.preview(ctx, passport_id, data.organization_id, data.sections, data.days)


@router.post("/passport/{passport_id}/shares", status_code=201)
async def share_create(passport_id: uuid.UUID, data: ShareCreateIn, ctx: Ctx = Depends(PASSPORT)) -> dict:
    return await svc.create_share(ctx, passport_id, data.organization_id, data.sections, data.days, data.purpose,
                                  data.accepted, data.preview_digest)


# Revocation, history and requests stay available on every plan: an owner must always be able to withdraw consent.
@router.get("/shares")
async def shares(ctx: Ctx = Depends(business_ctx)) -> dict:
    return {"shares": await svc.list_shares(ctx), "access": await svc.access_history(ctx, limit=100),
            "consents": await svc.consent_history(ctx)}


@router.post("/shares/{grant_id}/revoke")
async def revoke(grant_id: uuid.UUID, ctx: Ctx = Depends(business_ctx)) -> dict:
    return await svc.revoke(ctx, grant_id)


@router.get("/shares/{grant_id}/access")
async def share_access(grant_id: uuid.UUID, ctx: Ctx = Depends(business_ctx)) -> dict:
    return {"access": await svc.access_history(ctx, grant_id)}


@router.get("/info-requests")
async def info_requests(ctx: Ctx = Depends(business_ctx)) -> dict:
    return {"requests": await svc.list_requests(ctx)}


@router.post("/info-requests/{request_id}/respond")
async def respond(request_id: uuid.UUID, data: RespondIn, ctx: Ctx = Depends(business_ctx)) -> dict:
    return await svc.respond(ctx, request_id, data.status, data.response)


# ============================================================================================ financing partner
financier_only = require_roles("financier")


class FCtx:
    def __init__(self, db: AsyncSession, user: User, org: Organization, request: Request):
        self.db, self.user, self.org, self.request = db, user, org, request


async def financier_ctx(request: Request, user: User = Depends(financier_only), db: AsyncSession = Depends(get_db)) -> FCtx:
    await require_flag(db, "financier_portal")
    org = await db.get(Organization, user.organization_id) if user.organization_id else None
    if org is None or org.type != "financier":
        raise license_required()
    lic = await org_license(db, org.id)
    if not lic["active"] or "org_access" not in lic["features"]:
        raise license_required()
    return FCtx(db, user, org, request)


def _ip(f: FCtx) -> str | None:
    return hash_ip(client_ip(f.request))


async def _log(f: FCtx, g: ShareGrant, action: str) -> None:
    f.db.add(ShareAccess(grant_id=g.id, business_id=g.business_id, organization_id=g.organization_id,
                         actor_user_id=f.user.id, action=action, ip_hash=_ip(f), occurred_at=datetime.now(UTC)))
    await audit(f.db, f"share.{action}", request=f.request, actor_user_id=f.user.id, business_id=g.business_id,
                target_type="share_grant", target_id=str(g.id), meta={"organization_id": str(g.organization_id)})


async def _denied(f: FCtx, grant_id: uuid.UUID | None, token_hash: str | None) -> AppError:
    state = (await f.db.execute(text("SELECT app_share_denial(:g, :t)"), {"g": grant_id, "t": token_hash})).scalar_one()
    await audit(f.db, "security.share_access_denied", request=f.request, actor_user_id=f.user.id,
                target_type="share_grant", target_id=str(grant_id) if grant_id else None, meta={"state": state})
    await f.db.commit()
    if state == "denied_revoked":
        return AppError(410, "share_revoked", "ألغى صاحب المشروع هذه المشاركة", "The business owner revoked this share")
    if state == "denied_expired":
        return AppError(410, "share_expired", "انتهت مدة هذه المشاركة", "This share has expired")
    return AppError(404, "share_not_found", "المشاركة غير موجودة أو غير مصرّح بها", "Share not found or not authorized")


async def _grant(f: FCtx, grant_id: uuid.UUID) -> ShareGrant:
    # RLS returns the grant only to its organization, only while not revoked and not expired
    g = (await f.db.execute(select(ShareGrant).where(ShareGrant.id == grant_id))).scalar_one_or_none()
    if g is None:
        raise await _denied(f, grant_id, None)
    return g


def _profile_card(g: ShareGrant) -> dict:
    s = g.snapshot
    prof = s["sections"]["profile"]
    hl = s["sections"].get("health")
    rev = s["sections"].get("revenue")
    return {"grant_id": str(g.id), "business": {"name": prof["name"], "sector": prof["sector"], "wilayat": prof["wilayat"]},
            "sections": g.sections, "shared_at": g.created_at.isoformat(), "expires_at": g.expires_at.isoformat(),
            "period": s["period"], "is_demo": s.get("is_demo", False), "purpose": g.purpose,
            "health": None if not hl else {"status": hl["status"], "score": hl.get("score"), "band": hl.get("band")},
            "average_monthly_revenue_baisa": rev["average_monthly_baisa"] if rev else None}


@financier_router.get("/overview")
async def financier_overview(f: FCtx = Depends(financier_ctx)) -> dict:
    gs = (await f.db.execute(select(ShareGrant).order_by(ShareGrant.created_at.desc()))).scalars().all()
    reqs = (await f.db.execute(select(InfoRequest).order_by(InfoRequest.created_at.desc()).limit(50))).scalars().all()
    lic = await org_license(f.db, f.org.id)
    soon = sum(1 for g in gs if (g.expires_at - datetime.now(UTC)).days < 3)
    names = {str(g.id): g.snapshot["sections"]["profile"]["name"] for g in gs}
    return {"organization": {"id": str(f.org.id), "name": {"ar": f.org.name_ar, "en": f.org.name_en},
                             "is_demo": f.org.is_demo}, "license": lic,
            "counts": {"active_profiles": len(gs), "expiring_soon": soon,
                       "open_requests": sum(1 for r in reqs if r.status == "open"),
                       "answered_requests": sum(1 for r in reqs if r.status in ("answered", "declined"))},
            "profiles": [_profile_card(g) for g in gs],
            "requests": [svc.request_out(r) | {"business_name": names.get(str(r.grant_id))} for r in reqs],
            "policy": {"auto_decisions": False, "data_basis": "self_reported_unaudited"}}


class OpenIn(BaseModel):
    token: str = Field(min_length=20, max_length=100)


@financier_router.post("/open")
@limiter.limit("20/minute")
async def open_link(request: Request, data: OpenIn, f: FCtx = Depends(financier_ctx)) -> dict:  # noqa: ARG001
    th = sha256_hex(data.token.encode())
    g = (await f.db.execute(select(ShareGrant).where(ShareGrant.token_hash == th))).scalar_one_or_none()
    if g is None:
        raise await _denied(f, None, th)
    await _log(f, g, "link_opened")
    await f.db.commit()
    return {"grant_id": str(g.id)}


@financier_router.get("/profiles/{grant_id}")
async def profile(grant_id: uuid.UUID, f: FCtx = Depends(financier_ctx)) -> dict:
    g = await _grant(f, grant_id)
    ok = verify(g.snapshot, g.snapshot_sha256, g.signature)
    await _log(f, g, "viewed")
    await f.db.commit()
    reqs = (await f.db.execute(select(InfoRequest).where(InfoRequest.grant_id == g.id)
                               .order_by(InfoRequest.created_at.desc()))).scalars().all()
    return {"card": _profile_card(g), "snapshot": g.snapshot, "integrity": ok, "code": code_of(g.snapshot_sha256),
            "requests": [svc.request_out(r) for r in reqs], "info_items": list(INFO_ITEMS),
            "policy": {"auto_decisions": False, "data_basis": "self_reported_unaudited"}}


@financier_router.get("/profiles/{grant_id}/pdf")
async def profile_pdf(grant_id: uuid.UUID, f: FCtx = Depends(financier_ctx)) -> Response:
    g = await _grant(f, grant_id)
    if sha256_hex(g.pdf) != g.pdf_sha256:
        raise AppError(409, "pdf_integrity_failed", "تعذر التحقق من سلامة الملف", "PDF integrity check failed")
    await _log(f, g, "pdf_downloaded")
    await f.db.commit()
    return Response(g.pdf, media_type="application/pdf", headers={
        "content-disposition": f'attachment; filename="dafter-passport-{code_of(g.snapshot_sha256)}.pdf"'})


class RequestIn(BaseModel):
    items: list[Literal[INFO_ITEMS]] = Field(min_length=1, max_length=len(INFO_ITEMS))  # type: ignore[valid-type]
    message: str = Field("", max_length=1000)


@financier_router.post("/profiles/{grant_id}/requests", status_code=201)
async def request_info(grant_id: uuid.UUID, data: RequestIn, f: FCtx = Depends(financier_ctx)) -> dict:
    g = await _grant(f, grant_id)
    r = InfoRequest(id=uuid.uuid4(), grant_id=g.id, business_id=g.business_id, organization_id=g.organization_id,
                    requested_by=f.user.id, items=list(dict.fromkeys(data.items)), message=data.message.strip(),
                    status="open", created_at=datetime.now(UTC))
    f.db.add(r)
    await _log(f, g, "info_requested")
    await f.db.flush()
    await f.db.execute(text("SELECT app_notify_info_request(:r)"), {"r": r.id})
    await f.db.commit()
    return svc.request_out(r)


# ============================================================================================ verification (public)
def _verify_out(row) -> dict:  # noqa: ANN001
    ok = verify(row.snapshot, row.snapshot_sha256, row.signature)
    now = datetime.now(UTC)
    st = None
    if row.kind == "share":
        st = "revoked" if row.revoked_at else "expired" if row.expires_at <= now else "active"
    return {"found": True, "valid_signature": ok, "kind": row.kind, "code": code_of(row.snapshot_sha256),
            "issued_at": row.issued_at.isoformat(), "period": row.snapshot.get("period"),
            "sections": list(row.snapshot.get("sections", {}).keys()), "is_demo": row.snapshot.get("is_demo", False),
            "share_status": st, "data_basis": row.snapshot.get("data_basis", {}).get("code"),
            "note": {"ar": "التحقق يثبت أن الوثيقة لم تتغير منذ إصدارها، ولا يثبت صحة البيانات المدخلة ذاتياً.",
                     "en": "Verification proves the document is unchanged since it was issued; it does not prove the "
                           "accuracy of self-reported data."}}


@verify_router.get("")
@limiter.limit("20/minute")
async def verify_code(request: Request, code: str = Query(min_length=16, max_length=40),  # noqa: ARG001
                      db: AsyncSession = Depends(get_db)) -> dict:
    pre = sha_prefix_from_code(code)
    if pre is None:
        raise AppError(422, "invalid_code", "رمز تحقق غير صالح", "Invalid verification code")
    row = (await db.execute(text("SELECT * FROM verify_document(:p, NULL)"), {"p": pre})).first()
    return _verify_out(row) if row else {"found": False}


@verify_router.post("/pdf")
@limiter.limit("10/minute")
async def verify_pdf(request: Request, file: UploadFile = File(...), db: AsyncSession = Depends(get_db)) -> dict:  # noqa: ARG001
    data = await file.read(5_000_001)
    if len(data) > 5_000_000:
        raise AppError(422, "file_too_large", "الملف كبير جداً", "File too large")
    row = (await db.execute(text("SELECT * FROM verify_document(NULL, :h)"), {"h": sha256_hex(data)})).first()
    if row is None:
        return {"found": False, "pdf_matches": False,
                "note": {"ar": "هذا الملف لا يطابق أي وثيقة مشاركة صادرة من دفتر (قد يكون معدّلاً).",
                         "en": "This file does not match any shared document issued by DAFTER (it may have been altered)."}}
    return _verify_out(row) | {"pdf_matches": True}
