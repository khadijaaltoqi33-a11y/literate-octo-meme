"""Passport generation, consent-based sharing, revocation, access history and information requests (owner side).

Sharing rules (enforced here AND in the database):
* only the business owner can share; the `passport_sharing` feature flag must be on; the plan must include it;
* the receiving organization must be an authorized financing organization (active institutional licence);
* the owner must have seen the exact preview and accepted it (`accepted: true` + the preview's digest);
* a consent record (consent_type share_grant) is written for every share and every revocation;
* the link token is random, shown once, and stored only as a SHA-256 hash;
* RLS hides a grant from the organization as soon as it is revoked or expires.
"""

from __future__ import annotations

import secrets
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError

from app.audit.service import audit
from app.core.config import get_settings
from app.core.errors import AppError
from app.core.http import client_ip
from app.core.security import hash_ip
from app.finance.deps import Ctx
from app.models import ConsentRecord, InfoRequest, Organization, Passport, ShareAccess, ShareGrant, User
from app.models.passport import PASSPORT_SECTIONS
from app.passport.pdf import build_passport_pdf
from app.passport.signing import code_of, sha256_hex, sign, verify
from app.passport.snapshot import build_snapshot, filter_snapshot
from app.platform.config import require_flag, setting

CONSENT_VERSION = "share-2026-12"
NOT_FOUND = AppError(404, "passport_not_found", "الجواز غير موجود", "Passport not found")


def _now() -> datetime:
    return datetime.now(UTC)


def verify_url(sha: str) -> str:
    return f"{get_settings().public_app_url.rstrip('/')}/verify?code={code_of(sha)}"


def require_owner(ctx: Ctx) -> None:
    if ctx.member_role != "owner":
        raise AppError(403, "forbidden", "هذا الإجراء لمالك المشروع فقط", "Only the business owner can do this")


def passport_summary(p: Passport) -> dict:
    return {"id": str(p.id), "version": p.version, "period_from": p.period_from.isoformat(),
            "period_to": p.period_to.isoformat(), "months": p.months, "generated_at": p.generated_at.isoformat(),
            "code": code_of(p.snapshot_sha256)}


async def generate(ctx: Ctx, months: int) -> Passport:
    require_owner(ctx)
    version = (await ctx.db.execute(select(func.coalesce(func.max(Passport.version), 0)).where(
        Passport.business_id == ctx.business_id))).scalar_one() + 1
    pid = uuid.uuid4()
    snap = await build_snapshot(ctx, months, passport_id=pid, version=version)
    sha, sig = sign(snap)
    p = Passport(id=pid, business_id=ctx.business_id, version=version,
                 period_from=datetime.fromisoformat(snap["period"]["from"]).date(),
                 period_to=datetime.fromisoformat(snap["period"]["to"]).date(), months=snap["period"]["months"],
                 snapshot=snap, snapshot_sha256=sha, signature=sig, generated_by=ctx.user.id,
                 generated_at=datetime.fromisoformat(snap["generated_at"]))
    ctx.db.add(p)
    await audit(ctx.db, "passport.generated", request=ctx.request, actor_user_id=ctx.user.id,
                business_id=ctx.business_id, target_type="passport", target_id=str(pid),
                meta={"version": version, "months": p.months, "code": code_of(sha)})
    await ctx.db.commit()
    return p


async def get_passport(ctx: Ctx, pid: uuid.UUID) -> Passport:
    p = (await ctx.db.execute(select(Passport).where(Passport.id == pid, Passport.business_id == ctx.business_id))
         ).scalar_one_or_none()
    if p is None:
        raise NOT_FOUND
    return p


def passport_detail(p: Passport) -> dict:
    return passport_summary(p) | {"snapshot": p.snapshot, "integrity": verify(p.snapshot, p.snapshot_sha256, p.signature),
                                  "verify_url": verify_url(p.snapshot_sha256)}


async def passport_pdf(ctx: Ctx, pid: uuid.UUID, lang: str) -> tuple[bytes, Passport]:
    p = await get_passport(ctx, pid)
    if not verify(p.snapshot, p.snapshot_sha256, p.signature):
        raise AppError(409, "passport_integrity_failed", "تعذر التحقق من سلامة الجواز", "Passport integrity check failed")
    pdf = build_passport_pdf(p.snapshot, lang=lang, verify_url=verify_url(p.snapshot_sha256),
                             code=code_of(p.snapshot_sha256))
    await audit(ctx.db, "passport.pdf_downloaded", request=ctx.request, actor_user_id=ctx.user.id,
                business_id=ctx.business_id, target_type="passport", target_id=str(pid), meta={"lang": lang})
    await ctx.db.commit()
    return pdf, p


# ------------------------------------------------------------------------------------------------ sharing
async def authorized_financiers(ctx: Ctx) -> list[dict]:
    rows = (await ctx.db.execute(text("SELECT id, name_ar, name_en, is_demo FROM app_authorized_financiers()"))).all()
    return [{"id": str(r.id), "name": {"ar": r.name_ar, "en": r.name_en}, "is_demo": r.is_demo} for r in rows]


def _sections(sections: list[str]) -> list[str]:
    bad = [s for s in sections if s not in PASSPORT_SECTIONS]
    if bad:
        raise AppError(422, "invalid_sections", "أقسام غير معروفة", "Unknown sections", {"sections": bad})
    return ["profile"] + [s for s in PASSPORT_SECTIONS if s in sections and s != "profile"]


async def _org(ctx: Ctx, org_id: uuid.UUID) -> dict:
    org = next((o for o in await authorized_financiers(ctx) if o["id"] == str(org_id)), None)
    if org is None:
        raise AppError(422, "organization_not_authorized", "هذه الجهة ليست جهة تمويل مصرّحاً لها",
                       "This organization is not an authorized financing organization")
    return org


async def _days(ctx: Ctx, days: int | None) -> int:
    mx = await setting(ctx.db, "share_max_days")
    d = days or await setting(ctx.db, "share_default_days")
    if not 1 <= d <= mx:
        raise AppError(422, "invalid_duration", f"مدة الوصول يجب أن تكون بين 1 و{mx} يوماً",
                       f"Access period must be between 1 and {mx} days", {"max_days": mx})
    return d


async def preview(ctx: Ctx, pid: uuid.UUID, org_id: uuid.UUID, sections: list[str], days: int | None) -> dict:
    """Exactly what would be shared, with whom and until when. Nothing is written."""
    require_owner(ctx)
    await require_flag(ctx.db, "passport_sharing")
    p = await get_passport(ctx, pid)
    secs = _sections(sections)
    org = await _org(ctx, org_id)
    d = await _days(ctx, days)
    shared = filter_snapshot(p.snapshot, secs)
    expires = (_now() + timedelta(days=d)).replace(microsecond=0)
    digest, _ = sign({"passport": str(p.id), "org": org["id"], "sections": secs, "days": d})
    return {"passport": passport_summary(p), "organization": org, "sections": secs,
            "not_shared": [s for s in PASSPORT_SECTIONS if s not in secs], "days": d,
            "expires_at": expires.isoformat(), "snapshot": shared, "preview_digest": digest,
            "consent_version": CONSENT_VERSION,
            "consent_text": {
                "ar": f"أوافق على أن تطّلع «{org['name']['ar']}» على الأقسام المحددة أعلاه فقط من جوازي المالي، "
                      f"لمدة {d} يوماً "
                      "تنتهي تلقائياً، وأعلم أنني أستطيع إلغاء الوصول في أي وقت، وأن البيانات مُدخلة ذاتياً وغير مدققة، "
                      "وأن دفتر لا يتخذ أي قرار تمويلي.",
                "en": f"I agree that “{org['name']['en']}” may view only the sections selected above from my financial "
                      f"passport, for {d} days after which access ends automatically. I can revoke access at any time. "
                      "The data is self-reported and unaudited, and DAFTER makes no financing decision."}}


async def create_share(ctx: Ctx, pid: uuid.UUID, org_id: uuid.UUID, sections: list[str], days: int | None,
                       purpose: str, accepted: bool, preview_digest: str) -> dict:
    require_owner(ctx)
    await require_flag(ctx.db, "passport_sharing")
    pv = await preview(ctx, pid, org_id, sections, days)
    if not accepted:
        raise AppError(422, "consent_required", "يجب الموافقة الصريحة قبل المشاركة",
                       "Explicit consent is required before sharing")
    if preview_digest != pv["preview_digest"]:
        raise AppError(409, "preview_changed", "تغيّرت تفاصيل المشاركة؛ راجع المعاينة مرة أخرى",
                       "The sharing details changed; please review the preview again")
    p = await get_passport(ctx, pid)
    if not verify(p.snapshot, p.snapshot_sha256, p.signature):
        raise AppError(409, "passport_integrity_failed", "تعذر التحقق من سلامة الجواز", "Passport integrity check failed")
    gid = uuid.uuid4()
    now = _now().replace(microsecond=0)
    expires = now + timedelta(days=pv["days"])
    consent = ConsentRecord(id=uuid.uuid4(), user_id=ctx.user.id, business_id=ctx.business_id,
                            consent_type="share_grant", version=CONSENT_VERSION, granted=True, subject_id=gid,
                            ip_hash=hash_ip(client_ip(ctx.request)) if ctx.request else None)
    ctx.db.add(consent)
    await ctx.db.flush()
    shared = filter_snapshot(p.snapshot, pv["sections"], grant_id=str(gid))
    shared["share"] = {"organization": pv["organization"]["name"], "expires_at": expires.isoformat(),
                       "consent_id": str(consent.id), "purpose": purpose}
    sha, sig = sign(shared)
    org_name = pv["organization"]["name"]["ar"]
    pdf = build_passport_pdf(shared, lang="ar", verify_url=verify_url(sha), code=code_of(sha),
                             share={"organization": org_name, "expires_at": expires.isoformat(),
                                    "consent_id": str(consent.id)})
    token = secrets.token_urlsafe(32)
    g = ShareGrant(id=gid, business_id=ctx.business_id, passport_id=p.id, organization_id=org_id,
                   sections=pv["sections"], purpose=purpose, snapshot=shared, snapshot_sha256=sha, signature=sig,
                   pdf=pdf, pdf_sha256=sha256_hex(pdf), token_hash=sha256_hex(token.encode()), consent_id=consent.id,
                   created_by=ctx.user.id, created_at=now, expires_at=expires)
    ctx.db.add(g)
    await audit(ctx.db, "share.created", request=ctx.request, actor_user_id=ctx.user.id, business_id=ctx.business_id,
                target_type="share_grant", target_id=str(gid),
                meta={"organization_id": str(org_id), "sections": pv["sections"], "days": pv["days"],
                      "consent_id": str(consent.id), "passport_version": p.version})
    await ctx.db.commit()
    link = f"{get_settings().public_app_url.rstrip('/')}/share/{token}"
    return grant_out(g, {str(org_id): pv["organization"]}) | {"link": link, "link_shown_once": True}


def grant_status(g: ShareGrant, now: datetime | None = None) -> str:
    now = now or _now()
    return "revoked" if g.revoked_at else "expired" if g.expires_at <= now else "active"


def grant_out(g: ShareGrant, orgs: dict[str, dict]) -> dict:
    return {"id": str(g.id), "passport_id": str(g.passport_id), "organization": orgs.get(str(g.organization_id)),
            "sections": g.sections, "purpose": g.purpose, "created_at": g.created_at.isoformat(),
            "expires_at": g.expires_at.isoformat(), "revoked_at": g.revoked_at.isoformat() if g.revoked_at else None,
            "status": grant_status(g), "code": code_of(g.snapshot_sha256), "consent_id": str(g.consent_id)}


async def _org_names(ctx: Ctx, ids: set[uuid.UUID]) -> dict[str, dict]:
    if not ids:
        return {}
    rows = (await ctx.db.execute(select(Organization).where(Organization.id.in_(ids)))).scalars().all()
    return {str(o.id): {"id": str(o.id), "name": {"ar": o.name_ar, "en": o.name_en}, "is_demo": o.is_demo} for o in rows}


async def list_shares(ctx: Ctx) -> list[dict]:
    gs = (await ctx.db.execute(select(ShareGrant).where(ShareGrant.business_id == ctx.business_id)
                               .order_by(ShareGrant.created_at.desc()))).scalars().all()
    orgs = await _org_names(ctx, {g.organization_id for g in gs})
    counts = dict((await ctx.db.execute(select(ShareAccess.grant_id, func.count()).where(
        ShareAccess.business_id == ctx.business_id, ShareAccess.action.in_(("viewed", "pdf_downloaded")))
        .group_by(ShareAccess.grant_id))).all())
    last = dict((await ctx.db.execute(select(ShareAccess.grant_id, func.max(ShareAccess.occurred_at)).where(
        ShareAccess.business_id == ctx.business_id).group_by(ShareAccess.grant_id))).all())
    return [grant_out(g, orgs) | {"accesses": counts.get(g.id, 0),
                                  "last_access_at": last[g.id].isoformat() if g.id in last else None} for g in gs]


async def revoke(ctx: Ctx, gid: uuid.UUID) -> dict:
    require_owner(ctx)
    g = (await ctx.db.execute(select(ShareGrant).where(ShareGrant.id == gid, ShareGrant.business_id == ctx.business_id)
                              .with_for_update())).scalar_one_or_none()
    if g is None:
        raise AppError(404, "share_not_found", "المشاركة غير موجودة", "Share not found")
    if g.revoked_at is None:
        g.revoked_at, g.revoked_by = _now(), ctx.user.id
        ctx.db.add(ConsentRecord(user_id=ctx.user.id, business_id=ctx.business_id, consent_type="share_grant",
                                 version=CONSENT_VERSION, granted=False, subject_id=g.id,
                                 ip_hash=hash_ip(client_ip(ctx.request)) if ctx.request else None))
        await audit(ctx.db, "share.revoked", request=ctx.request, actor_user_id=ctx.user.id,
                    business_id=ctx.business_id, target_type="share_grant", target_id=str(g.id),
                    meta={"organization_id": str(g.organization_id), "was": grant_status(g)})
        await ctx.db.commit()
    return grant_out(g, await _org_names(ctx, {g.organization_id}))


async def access_history(ctx: Ctx, gid: uuid.UUID | None = None, limit: int = 200) -> list[dict]:
    q = (select(ShareAccess, User.full_name, Organization.name_ar, Organization.name_en)
         .outerjoin(User, User.id == ShareAccess.actor_user_id)
         .join(Organization, Organization.id == ShareAccess.organization_id)
         .where(ShareAccess.business_id == ctx.business_id))
    if gid:
        q = q.where(ShareAccess.grant_id == gid)
    rows = (await ctx.db.execute(q.order_by(ShareAccess.occurred_at.desc()).limit(limit))).all()
    return [{"id": str(a.id), "grant_id": str(a.grant_id), "action": a.action, "occurred_at": a.occurred_at.isoformat(),
             "actor": name, "organization": {"ar": ar, "en": en}} for a, name, ar, en in rows]


async def consent_history(ctx: Ctx) -> list[dict]:
    rows = (await ctx.db.execute(select(ConsentRecord).where(
        ConsentRecord.business_id == ctx.business_id, ConsentRecord.consent_type.in_(("share_grant", "aggregate_analytics")))
        .order_by(ConsentRecord.created_at.desc()).limit(200))).scalars().all()
    return [{"id": str(c.id), "type": c.consent_type, "granted": c.granted, "version": c.version,
             "subject_id": str(c.subject_id) if c.subject_id else None, "created_at": c.created_at.isoformat()}
            for c in rows]


# ------------------------------------------------------------------------------------------------ info requests
def request_out(r: InfoRequest, org: dict | None = None, requester: str | None = None) -> dict:
    return {"id": str(r.id), "grant_id": str(r.grant_id), "items": r.items, "message": r.message, "status": r.status,
            "response": r.response, "created_at": r.created_at.isoformat(),
            "responded_at": r.responded_at.isoformat() if r.responded_at else None,
            "organization": org, "requested_by": requester}


async def list_requests(ctx: Ctx) -> list[dict]:
    rows = (await ctx.db.execute(select(InfoRequest, User.full_name).outerjoin(User, User.id == InfoRequest.requested_by)
                                 .where(InfoRequest.business_id == ctx.business_id)
                                 .order_by(InfoRequest.created_at.desc()))).all()
    orgs = await _org_names(ctx, {r.organization_id for r, _ in rows})
    return [request_out(r, orgs.get(str(r.organization_id)), name) for r, name in rows]


async def respond(ctx: Ctx, rid: uuid.UUID, status: str, response: str) -> dict:
    require_owner(ctx)
    r = (await ctx.db.execute(select(InfoRequest).where(InfoRequest.id == rid, InfoRequest.business_id == ctx.business_id)
                              .with_for_update())).scalar_one_or_none()
    if r is None:
        raise AppError(404, "request_not_found", "الطلب غير موجود", "Request not found")
    if r.status != "open":
        raise AppError(409, "request_closed", "تم الرد على هذا الطلب مسبقاً", "This request was already answered")
    r.status, r.response, r.responded_by, r.responded_at = status, response, ctx.user.id, _now()
    await audit(ctx.db, "info_request.responded", request=ctx.request, actor_user_id=ctx.user.id,
                business_id=ctx.business_id, target_type="info_request", target_id=str(rid), meta={"status": status})
    try:
        await ctx.db.commit()
    except IntegrityError:
        await ctx.db.rollback()
        raise
    return request_out(r)
