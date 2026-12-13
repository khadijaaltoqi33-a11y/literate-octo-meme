"""System chart of accounts and default categories, created for every business."""

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Account, Category

# code, subtype, type, name_ar, name_en
SYSTEM_ACCOUNTS: list[tuple[str, str, str, str, str]] = [
    ("1000", "cash", "asset", "الصندوق (نقد)", "Cash"),
    ("1010", "bank", "asset", "الحساب البنكي", "Bank"),
    ("1100", "receivable", "asset", "ذمم العملاء (مبالغ لك)", "Accounts receivable"),
    ("1200", "inventory", "asset", "المخزون والمواد الخام", "Inventory & raw materials"),
    ("2000", "payable", "liability", "ذمم الموردين (مبالغ عليك)", "Accounts payable"),
    ("3000", "owner_capital", "equity", "رأس مال المالك", "Owner capital"),
    ("3100", "owner_drawings", "equity", "مسحوبات المالك", "Owner drawings"),
    ("4000", "sales", "revenue", "المبيعات", "Sales"),
    ("4010", "sales_discounts", "contra_revenue", "خصومات المبيعات", "Sales discounts"),
    ("4020", "sales_returns", "contra_revenue", "مردودات المبيعات", "Sales returns"),
    ("4100", "other_income", "revenue", "إيرادات أخرى", "Other income"),
    ("5000", "cogs", "expense", "تكلفة البضاعة المباعة", "Cost of goods sold"),
    ("5100", "opex", "expense", "المصروفات التشغيلية", "Operating expenses"),
]

# kind, key, name_ar, name_en
SYSTEM_CATEGORIES: list[tuple[str, str, str, str]] = [
    ("expense", "rent", "إيجار", "Rent"),
    ("expense", "utilities", "كهرباء وماء", "Electricity & water"),
    ("expense", "transport", "نقل وتوصيل", "Transport & delivery"),
    ("expense", "packaging", "تغليف", "Packaging"),
    ("expense", "marketing", "تسويق وإعلان", "Marketing"),
    ("expense", "wages", "أجور ومساعدة", "Wages & help"),
    ("expense", "telecom", "اتصالات وإنترنت", "Phone & internet"),
    ("expense", "maintenance", "صيانة", "Maintenance"),
    ("expense", "fees", "رسوم وتراخيص", "Fees & licences"),
    ("expense", "supplies", "مستلزمات وأدوات", "Supplies & tools"),
    ("expense", "other_expense", "مصروفات أخرى", "Other expenses"),
    ("income", "grants", "دعم ومنح", "Grants & support"),
    ("income", "side_services", "خدمات إضافية", "Side services"),
    ("income", "other_income", "إيرادات أخرى", "Other income"),
]


async def ensure_ledger_setup(db: AsyncSession, business_id: uuid.UUID) -> None:
    """Idempotently create the system accounts and categories (tenant context must be this business)."""
    have = set((await db.execute(select(Account.subtype).where(Account.business_id == business_id))).scalars())
    for code, subtype, typ, ar, en in SYSTEM_ACCOUNTS:
        if subtype not in have:
            db.add(Account(business_id=business_id, code=code, subtype=subtype, type=typ, name_ar=ar, name_en=en))
    keys = set((await db.execute(select(Category.key).where(
        Category.business_id == business_id, Category.is_system.is_(True)))).scalars())
    for kind, key, ar, en in SYSTEM_CATEGORIES:
        if key not in keys:
            db.add(Category(business_id=business_id, kind=kind, key=key, name_ar=ar, name_en=en, is_system=True))
    await db.flush()


async def account_ids(db: AsyncSession, business_id: uuid.UUID) -> dict[str, uuid.UUID]:
    rows = (await db.execute(select(Account.subtype, Account.id).where(Account.business_id == business_id))).all()
    if len(rows) < len(SYSTEM_ACCOUNTS):
        await ensure_ledger_setup(db, business_id)
        rows = (await db.execute(select(Account.subtype, Account.id).where(Account.business_id == business_id))).all()
    return {s: i for s, i in rows}
