import uuid
from datetime import UTC, datetime

from fastapi import Request
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit.service import audit
from app.businesses.logo import logo_version
from app.businesses.schemas import BusinessOut, FixedExpenseOut, OnboardingIn, ProfileOut
from app.core.db import set_tenant
from app.core.errors import AppError
from app.core.http import client_ip
from app.core.money import format_omr, sum_baisa
from app.core.security import hash_ip
from app.models import Business, BusinessMember, BusinessProfile, ConsentRecord, User

MAX_BUSINESSES_PER_USER = 5
CONSENT_VERSION = "2026-12"
NOT_FOUND = AppError(404, "business_not_found", "المشروع غير موجود", "Business not found")


async def create_business(db: AsyncSession, user: User, data: OnboardingIn, request: Request,
                          *, is_demo: bool = False) -> uuid.UUID:
    set_tenant(db, user_id=user.id)
    await db.commit()
    count = (await db.execute(select(func.count()).select_from(BusinessMember)
                              .where(BusinessMember.user_id == user.id))).scalar_one()
    if count >= MAX_BUSINESSES_PER_USER:
        raise AppError(409, "business_limit", "وصلت للحد الأقصى لعدد المشاريع", "Business limit reached")
    bid = uuid.uuid4()
    set_tenant(db, user_id=user.id, business_id=bid)
    await db.commit()  # new transaction carries app.business_id = bid
    now = datetime.now(UTC)
    db.add(Business(id=bid, name=data.name, category=data.category, wilayat=data.wilayat,
                    created_by=user.id, is_demo=is_demo, onboarding_completed_at=now))
    await db.flush()
    db.add(BusinessMember(business_id=bid, user_id=user.id, member_role="owner", created_at=now))
    db.add(BusinessProfile(
        business_id=bid, products_description=data.products_description,
        recording_method=data.recording_method, has_fixed_expenses=data.has_fixed_expenses,
        fixed_expenses=[{"label": f.label, "monthly_baisa": f.monthly_baisa} for f in data.fixed_expenses],
        payment_methods=list(data.payment_methods), aggregate_consent=data.aggregate_consent))
    from app.platform.plans import start_trial  # local import: platform depends on finance, finance on businesses
    await start_trial(db, bid, is_demo=is_demo)
    db.add(ConsentRecord(user_id=user.id, business_id=bid, consent_type="aggregate_analytics",
                         version=CONSENT_VERSION, granted=data.aggregate_consent,
                         ip_hash=hash_ip(client_ip(request)) if request else None))
    await audit(db, "business.onboarded", request=request, actor_user_id=user.id, business_id=bid,
                target_type="business", target_id=str(bid),
                meta={"category": data.category, "wilayat": data.wilayat, "is_demo": is_demo})
    await db.commit()
    return bid


async def list_businesses(db: AsyncSession, user: User) -> list[BusinessOut]:
    set_tenant(db, user_id=user.id)
    await db.commit()
    ids = (await db.execute(select(BusinessMember.business_id).where(BusinessMember.user_id == user.id))).scalars()
    return [await get_business(db, user, bid) for bid in list(ids)]


async def get_business(db: AsyncSession, user: User, business_id: uuid.UUID) -> BusinessOut:
    """Membership is verified first; only then is the tenant context switched to this business (RLS)."""
    set_tenant(db, user_id=user.id)
    await db.commit()
    role = (await db.execute(select(BusinessMember.member_role).where(
        BusinessMember.user_id == user.id, BusinessMember.business_id == business_id))).scalar_one_or_none()
    if role is None:
        raise NOT_FOUND
    set_tenant(db, user_id=user.id, business_id=business_id)
    await db.commit()
    b = await db.get(Business, business_id)
    if b is None:
        raise NOT_FOUND
    p = await db.get(BusinessProfile, business_id)
    profile = None
    if p is not None:
        items = [FixedExpenseOut(label=e["label"], monthly_baisa=int(e["monthly_baisa"]),
                                 monthly_amount=format_omr(int(e["monthly_baisa"]))) for e in p.fixed_expenses]
        total = sum_baisa([i.monthly_baisa for i in items])
        profile = ProfileOut(products_description=p.products_description, recording_method=p.recording_method,
                             has_fixed_expenses=p.has_fixed_expenses, fixed_expenses=items,
                             fixed_expenses_total_baisa=total, fixed_expenses_total=format_omr(total),
                             payment_methods=list(p.payment_methods), aggregate_consent=p.aggregate_consent)
    return BusinessOut(id=b.id, name=b.name, category=b.category, wilayat=b.wilayat, governorate=b.governorate,
                       currency=b.currency, is_demo=b.is_demo, my_role=role,
                       onboarding_completed_at=b.onboarding_completed_at, created_at=b.created_at, profile=profile,
                       logo_version=await logo_version(db, business_id))
