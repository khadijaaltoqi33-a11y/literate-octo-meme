"""Create FICTIONAL demonstration accounts. Every record created here is flagged is_demo=true, and demo
emails use the reserved `demo.dafter.example` domain which public registration rejects, so demo data can
never be confused with real users.

Usage:  python -m app.demo.seed            (idempotent: existing demo accounts/data are left unchanged)
        python -m app.demo.seed --reset    (deletes the financial records of DEMO businesses only, then regenerates)
Password for all demo accounts comes from DEMO_ACCOUNT_PASSWORD.
"""

import asyncio
import sys
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

from sqlalchemy import insert, select, text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.auth.schemas import DEMO_EMAIL_DOMAIN
from app.businesses.schemas import FixedExpenseIn, OnboardingIn
from app.businesses.service import create_business, list_businesses
from app.core.config import get_settings
from app.core.db import dispose_engine, get_sessionmaker
from app.core.security import hash_password, password_problems
from app.models import EconPanelBusiness, EconPanelMonth, Organization, Subscription, User

ORGS = [
    {"key": "fund", "name_ar": "صندوق التمويل التجريبي (جهة وهمية)", "name_en": "Demo Finance Fund (fictional)",
     "type": "financier"},
    {"key": "econ", "name_ar": "مرصد التنمية التجريبي (جهة وهمية)", "name_en": "Demo Development Observatory (fictional)",
     "type": "economic_dev"},
]

OWNERS = [
    {"email": "umsalem", "full_name": "أم سالم (حساب تجريبي)", "business": OnboardingIn(
        name="حلويات أم سالم", category="sweets_bakery", wilayat="ibra",
        products_description="حلوى عُمانية، كيك زعفران، لقيمات، خبز رخال",
        recording_method="paper_notebook", has_fixed_expenses=True,
        fixed_expenses=[FixedExpenseIn(label="غاز", monthly_amount="6.500"),
                        FixedExpenseIn(label="إنترنت", monthly_amount="15")],
        payment_methods=["cash", "bank_transfer", "credit"], aggregate_consent=True)},
    {"email": "khalid", "full_name": "خالد (حساب تجريبي)", "business": OnboardingIn(
        name="بقالة الخير", category="small_store", wilayat="al_mudhaibi",
        products_description="مواد غذائية، مشروبات، منظفات", recording_method="excel", has_fixed_expenses=True,
        fixed_expenses=[FixedExpenseIn(label="إيجار المحل", monthly_amount="180"),
                        FixedExpenseIn(label="كهرباء", monthly_amount="42.750"),
                        FixedExpenseIn(label="راتب عامل", monthly_amount="150")],
        payment_methods=["cash", "credit"], aggregate_consent=True)},
    {"email": "maryam", "full_name": "مريم (حساب تجريبي)", "business": OnboardingIn(
        name="سعفيات مريم", category="handicrafts", wilayat="bidiyah",
        products_description="سلال وحصائر من سعف النخيل، هدايا تراثية", recording_method="memory",
        has_fixed_expenses=False, payment_methods=["cash", "bank_transfer"], aggregate_consent=False)},
    {"email": "hamad", "full_name": "حمد (حساب تجريبي)", "business": OnboardingIn(
        name="مقهى استراحة القابل", category="cafe", wilayat="al_qabil",
        products_description="قهوة عربية، كرك، شاي، سندويشات", recording_method="phone_notes", has_fixed_expenses=True,
        fixed_expenses=[FixedExpenseIn(label="إيجار", monthly_amount="120"),
                        FixedExpenseIn(label="كهرباء وماء", monthly_amount="35"),
                        FixedExpenseIn(label="راتب عامل", monthly_amount="180")],
        payment_methods=["cash", "bank_transfer"], aggregate_consent=True)},
    {"email": "saeed", "full_name": "سعيد (حساب تجريبي)", "business": OnboardingIn(
        name="منحل ومزرعة الوادي", category="agriculture", wilayat="wadi_bani_khalid",
        products_description="عسل سدر، تمور، ليمون عماني", recording_method="whatsapp", has_fixed_expenses=True,
        fixed_expenses=[FixedExpenseIn(label="كهرباء المضخة", monthly_amount="12")],
        payment_methods=["cash", "bank_transfer", "credit"], aggregate_consent=True)},
    {"email": "aisha", "full_name": "عائشة (حساب تجريبي)", "business": OnboardingIn(
        name="عطور وبخور عائشة", category="perfume_incense", wilayat="dima_wa_attaiyin",
        products_description="بخور، دهن عود، مخمريات، أطقم هدايا", recording_method="excel", has_fixed_expenses=True,
        fixed_expenses=[FixedExpenseIn(label="إنترنت", monthly_amount="10")],
        payment_methods=["cash", "bank_transfer", "credit"], aggregate_consent=True)},
]

STAFF = [
    {"email": "financier", "full_name": "محلل تمويل (حساب تجريبي)", "role": "financier", "org": "fund"},
    {"email": "analyst", "full_name": "محلل تنمية (حساب تجريبي)", "role": "econ_analyst", "org": "econ"},
    {"email": "admin", "full_name": "مدير النظام (حساب تجريبي)", "role": "admin", "org": None},
    {"email": "support", "full_name": "دعم فني — قراءة فقط (حساب تجريبي)", "role": "support", "org": None},
]


def demo_email(local: str) -> str:
    return f"{local}@{DEMO_EMAIL_DOMAIN}"


DEMO_TABLES = ["payment_allocations", "payments", "open_items", "journal_lines", "journal_entries", "transaction_items",
               "transactions", "product_aliases", "products", "parties", "categories", "accounts"]
# Everything a demonstration can create for a business, children first. Finance tables come last.
DEMO_ACTIVITY_TABLES = ["share_access_log", "info_requests", "share_grants", "passports", "ai_tool_executions",
                        "ai_pending_actions", "ai_messages", "ai_conversations", "notifications", "recommendations",
                        "monitor_settings", "subscriptions"]


async def purge_demo_finance(business_ids: list[uuid.UUID] | None = None) -> int:
    """Delete the records of is_demo businesses ONLY (all of them, or the given ones that are demo): financial
    records, AI conversations, recommendations, passports and shares. Maintenance role; ledger purge flag set
    locally. Users, businesses, memberships and the audit trail of the reset itself are kept."""
    eng = create_async_engine(get_settings().dsn("migrator"))
    async with eng.begin() as c:
        ids = (await c.execute(text("SELECT id FROM businesses WHERE is_demo AND (:all OR id = ANY(:only))"),
                               {"all": business_ids is None, "only": list(business_ids or [])})).scalars().all()
        if ids:
            await c.execute(text("SELECT set_config('app.allow_purge', 'on', true)"))
            p = {"ids": list(ids)}
            for t in DEMO_ACTIVITY_TABLES:
                await c.execute(text(f"DELETE FROM {t} WHERE business_id = ANY(:ids)"), p)  # noqa: S608
            await c.execute(text("DELETE FROM consent_records WHERE business_id = ANY(:ids) "
                                 "AND consent_type = 'share_grant'"), p)
            for t in DEMO_TABLES:
                await c.execute(text(f"DELETE FROM {t} WHERE business_id = ANY(:ids)"), p)  # noqa: S608
            await c.execute(text("DELETE FROM audit_logs WHERE business_id = ANY(:ids) AND target_type IN "
                                 "('transaction','product','party','category')"), p)
    await eng.dispose()
    return len(ids)


async def populate(ctx, category: str) -> dict:
    """Generate the synthetic history of one demo business, ensure its demonstration plan, then run the same
    analysis the scheduler runs (so recommendations exist from the first visit)."""
    from app.demo.finance import generate
    from app.finance.transactions import today_muscat
    from app.intel import monitor
    from app.platform.plans import start_trial

    if (await ctx.db.execute(select(Subscription).where(Subscription.business_id == ctx.business_id))
            ).scalar_one_or_none() is None:
        await start_trial(ctx.db, ctx.business_id, is_demo=True)
        await ctx.db.commit()
    n = await generate(ctx, category)
    stats: dict = {"transactions": n}
    if n:
        t = today_muscat()
        stats["recommendations"] = (await monitor.run_monitor(ctx, t, "scheduled")).get("created", 0)
        await monitor.run_weekly(ctx, t)
        await monitor.run_monthly(ctx, t)
        await ctx.db.commit()
    return stats


async def seed_finance() -> list[tuple[str, str, str]]:
    from app.finance.deps import open_business

    out = []
    async with get_sessionmaker()() as db:
        for u in OWNERS:
            user = (await db.execute(select(User).where(User.email == demo_email(u["email"])))).scalar_one()
            for b in await list_businesses(db, user):
                if not b.is_demo:
                    continue
                ctx = await open_business(db, user, b.id)
                st = await populate(ctx, b.category)
                if st["transactions"]:
                    out.append((user.email or "", "transactions", f"{b.name}: {st['transactions']}"))
    await dispose_engine()
    return out


LOGO_DIR = Path(__file__).parent / "logos"


async def _seed_logos(db) -> list[tuple[str, str, str]]:
    """Demo businesses with a bundled logo (app/demo/logos/<email>.webp) get it if they have none yet. The file
    goes through the same validation and re-encoding as an owner's upload."""
    from app.businesses.logo import save_logo
    from app.core.db import set_tenant
    from app.models import BusinessLogo

    out = []
    for u in OWNERS:
        f = LOGO_DIR / f"{u['email']}.webp"
        if not f.is_file():
            continue
        user = (await db.execute(select(User).where(User.email == demo_email(u["email"])))).scalar_one()
        for b in await list_businesses(db, user):
            if not b.is_demo or b.logo_version:
                continue
            set_tenant(db, user_id=user.id, business_id=b.id)
            await db.commit()
            if await db.get(BusinessLogo, b.id) is None:
                await save_logo(db, b.id, f.read_bytes())
                await db.commit()
                out.append((user.email or "", "logo", b.name))
    return out


async def seed() -> list[tuple[str, str, str]]:
    s = get_settings()
    if s.app_env == "production":
        raise SystemExit("Refusing to seed demo data in production.")
    if not s.demo_account_password:
        raise SystemExit("DEMO_ACCOUNT_PASSWORD is not set.")
    pw = s.demo_account_password.get_secret_value()
    if password_problems(pw):
        raise SystemExit("DEMO_ACCOUNT_PASSWORD is too weak (min 10 chars, not common).")
    pw_hash = hash_password(pw)

    # Users/organizations are not tenant data: created with the migrator role (organizations is read-only for the app).
    mig = create_async_engine(s.dsn("migrator"))
    created: list[tuple[str, str, str]] = []
    async with async_sessionmaker(mig, expire_on_commit=False)() as db:
        org_ids: dict[str, uuid.UUID] = {}
        for o in ORGS:
            q = select(Organization).where(Organization.name_en == o["name_en"])
            existing = (await db.execute(q)).scalar_one_or_none()
            if existing is None:
                existing = Organization(name_ar=o["name_ar"], name_en=o["name_en"], type=o["type"], is_demo=True)
                db.add(existing)
                await db.flush()
            org_ids[o["key"]] = existing.id
            if (await db.execute(select(Subscription).where(Subscription.organization_id == existing.id))
                    ).scalar_one_or_none() is None:   # demonstration institutional licence (no payment)
                db.add(Subscription(organization_id=existing.id, plan_code="institutional", cycle="annual",
                                    status="active", price_baisa=0, demo_mode=True, seats=5,
                                    current_period_end=datetime.now(UTC) + timedelta(days=365),
                                    license_features=["org_access"] if o["type"] == "financier"
                                    else ["econ_analytics", "institutional_reports"]))
                created.append((o["name_en"], "institutional", "demo licence"))
        for u in OWNERS + STAFF:
            email = demo_email(u["email"])
            if (await db.execute(select(User).where(User.email == email))).scalar_one_or_none():
                continue
            db.add(User(email=email, full_name=u["full_name"], password_hash=pw_hash, role=u.get("role", "owner"),
                        organization_id=org_ids.get(u.get("org") or ""), is_demo=True, locale="ar"))
            created.append((email, u.get("role", "owner"), "created"))
        await db.commit()
    await mig.dispose()

    # Businesses are tenant data: created through the normal service with the RLS-restricted app role.
    async with get_sessionmaker()() as db:
        for u in OWNERS:
            user = (await db.execute(select(User).where(User.email == demo_email(u["email"])))).scalar_one()
            if await list_businesses(db, user):
                continue
            await create_business(db, user, u["business"], request=None, is_demo=True)  # type: ignore[arg-type]
            created.append((user.email or "", "business", u["business"].name))
        created += await _seed_logos(db)
    await dispose_engine()
    return created


async def seed_econ_panel() -> list[tuple[str, str, str]]:
    """(Re)generate the SYNTHETIC regional panel for the last 24 complete months, then refresh the live view."""
    from app.econ.synthetic import generate
    from app.finance.transactions import today_muscat
    t = today_muscat()
    last = (t.replace(day=1) - timedelta(days=1)).replace(day=1)
    eng = create_async_engine(get_settings().dsn("migrator"))
    out: list[tuple[str, str, str]] = []
    async with eng.begin() as c:
        have = (await c.execute(text("SELECT max(month) FROM econ_panel_monthly"))).scalar_one()
        if have != last:
            biz, rows = generate(last)
            await c.execute(text("TRUNCATE econ_panel_businesses, econ_panel_monthly"))
            await c.execute(insert(EconPanelBusiness), biz)
            await c.execute(insert(EconPanelMonth), rows)
            out.append(("synthetic panel", "economy", f"{len(biz)} businesses x 24 months (synthetic)"))
        await c.execute(text("REFRESH MATERIALIZED VIEW econ_live_monthly"))
    await eng.dispose()
    return out


async def _amain() -> None:
    if "--reset" in sys.argv:
        if get_settings().app_env == "production":
            raise SystemExit("Refusing to reset demo data in production.")
        print(f"Purged financial records of {await purge_demo_finance()} demo businesses.")
    created = await seed()
    created += await seed_finance()
    created += await seed_econ_panel()
    if not created:
        print("Demo data already present; nothing to do.")
    for row in created:
        print("  +", " | ".join(row))
    print(f"Demo accounts use the domain @{DEMO_EMAIL_DOMAIN} and the password from DEMO_ACCOUNT_PASSWORD.")


if __name__ == "__main__":
    asyncio.run(_amain())
    sys.exit(0)
