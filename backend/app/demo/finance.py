"""Synthetic 12-month financial history for the FICTIONAL demo businesses (is_demo = true).

Deterministic (seeded per business) and generated through the real transaction service, so every demo record
passes the same validation, double-entry posting and RLS as real data. Source is tagged `demo`.
"""

from __future__ import annotations

import random
import uuid
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import func, select

from app.core.money import parse_omr
from app.core.text import normalize_name
from app.finance import posting
from app.finance.deps import Ctx
from app.finance.schemas import ProductIn, TxnIn
from app.finance.transactions import create_transaction, today_muscat
from app.models import Category, Party, Transaction

OUTFLOWS = {"purchase", "expense", "supplier_payment", "owner_withdrawal", "transfer"}


@dataclass(frozen=True)
class Profile:
    products: list[tuple[str, str, str, str]]       # name, price, unit cost, category
    customers: list[str]
    suppliers: list[str]
    sales_per_day: float
    qty: tuple[int, int]
    credit_share: float
    bank_share: float
    purchase_ratio: float                           # purchases ~ this x cost of goods sold
    monthly: list[tuple[str, str, str]]             # category key, amount, method
    occasional: list[tuple[str, str, str]]          # category key, amount range "a-b", description
    capital: str
    drawings: str
    peak_months: tuple[int, ...]


PROFILES: dict[str, Profile] = {
    "sweets_bakery": Profile(
        products=[("حلوى عمانية (علبة)", "4.500", "2.400", "حلويات"), ("كيك زعفران", "12.000", "3.400", "كيك"),
                  ("لقيمات (صحن)", "2.000", "0.900", "حلويات"), ("خبز رخال (ربطة)", "1.500", "0.700", "مخبوزات"),
                  ("تورتة مناسبات", "25.000", "13.500", "كيك")],
        customers=["أم أحمد", "بيت الشيخ سعيد", "قاعة الأفراح", "مدرسة إبراء", "نورة البلوشية"],
        suppliers=["مؤسسة الطحين الذهبي", "سوق إبراء المركزي"], sales_per_day=1.6, qty=(1, 6), credit_share=0.26,
        bank_share=0.35, purchase_ratio=1.04,
        monthly=[("utilities", "6.500", "cash"), ("telecom", "15.000", "bank_transfer"), ("wages", "90.000", "cash")],
        occasional=[("transport", "2-8", "توصيل طلبات"), ("marketing", "5-20", "إعلان إنستغرام")],
        capital="300", drawings="650-900", peak_months=(3, 4, 6, 12)),
    "small_store": Profile(
        products=[("أرز (كيس 5 كجم)", "3.200", "2.650", "مواد غذائية"), ("ماء (كرتون)", "1.100", "0.800", "مشروبات"),
                  ("حليب (علبة)", "0.950", "0.760", "ألبان"), ("منظف غسيل", "2.400", "1.850", "منظفات"),
                  ("بيض (طبق)", "1.700", "1.350", "مواد غذائية"), ("رصيد هاتف", "5.000", "4.800", "خدمات")],
        customers=["سالم المعمري", "بيت راشد", "مقهى الطريق", "عمال المزرعة"],
        suppliers=["شركة التوزيع الوطنية", "مزرعة الدواجن", "تاجر الجملة بالمضيبي"], sales_per_day=6.5, qty=(1, 8),
        credit_share=0.22, bank_share=0.25, purchase_ratio=1.04,
        monthly=[("rent", "180.000", "bank_transfer"), ("utilities", "42.750", "bank_transfer"),
                 ("wages", "150.000", "cash")],
        occasional=[("maintenance", "8-35", "صيانة الثلاجة"), ("fees", "10-25", "رسوم بلدية"),
                    ("transport", "5-15", "نقل بضاعة")],
        capital="1500", drawings="250-400", peak_months=(3, 4, 9)),
    "handicrafts": Profile(
        products=[("سلة سعف كبيرة", "9.000", "2.200", "سلال"), ("حصير سعف", "15.000", "6.000", "مفروشات"),
                  ("مكبة تراثية", "6.500", "2.300", "هدايا"), ("ورشة تعليم السعفيات", "20.000", "0", "خدمات")],
        customers=["متجر الهدايا بمسقط", "فندق الواحة", "معرض بدية التراثي"],
        suppliers=["مزارع النخيل ببدية"], sales_per_day=0.7, qty=(1, 4), credit_share=0.25, bank_share=0.5,
        purchase_ratio=1.04, monthly=[("telecom", "8.000", "cash")],
        occasional=[("transport", "4-15", "نقل للمعرض"), ("fees", "10-30", "رسوم مشاركة في معرض"),
                    ("supplies", "3-10", "خيوط وأدوات")],
        capital="150", drawings="60-120", peak_months=(1, 2, 11, 12)),
    "cafe": Profile(
        products=[("قهوة عربية (دلة)", "2.500", "0.600", "مشروبات"), ("كرك", "0.300", "0.090", "مشروبات"),
                  ("شاي حليب", "0.300", "0.080", "مشروبات"), ("سندويش", "0.800", "0.350", "مأكولات"),
                  ("عصير طازج", "1.200", "0.450", "مشروبات")],
        customers=["شركة المقاولات", "مكتب البريد"], suppliers=["موزع البن", "مخبز القابل"], sales_per_day=6.0,
        qty=(2, 15), credit_share=0.06, bank_share=0.3, purchase_ratio=1.04,
        monthly=[("rent", "120.000", "bank_transfer"), ("utilities", "35.000", "bank_transfer"),
                 ("wages", "180.000", "cash")],
        occasional=[("maintenance", "10-40", "صيانة آلة القهوة"), ("supplies", "5-20", "أكواب ومناديل")],
        capital="2000", drawings="200-350", peak_months=(1, 2, 12)),
    "agriculture": Profile(
        products=[("عسل سدر (كجم)", "28.000", "12.000", "عسل"), ("تمر خلاص (كجم)", "2.200", "0.900", "تمور"),
                  ("تمر مبسلي (كجم)", "3.000", "1.200", "تمور"), ("ليمون عماني (كجم)", "1.800", "0.700", "منتجات")],
        customers=["محل العسل بسناو", "سوق الوادي", "عميل جملة"], suppliers=["مستلزمات المناحل"],
        sales_per_day=1.0, qty=(1, 10), credit_share=0.2, bank_share=0.4, purchase_ratio=1.04,
        monthly=[("utilities", "12.000", "cash")],
        occasional=[("transport", "5-20", "نقل للسوق"), ("supplies", "10-40", "أدوات المنحل"),
                    ("wages", "20-60", "عمالة موسمية")],
        capital="800", drawings="100-250", peak_months=(7, 8, 10)),
    "perfume_incense": Profile(
        products=[("بخور فاخر (علبة)", "7.500", "2.100", "بخور"), ("دهن عود (تولة)", "18.000", "8.500", "عطور"),
                  ("مخمرية", "4.000", "1.300", "عطور"), ("طقم هدايا", "22.000", "9.000", "هدايا")],
        customers=["محل الهدايا بدماء", "أم خالد", "زبونة واتساب"], suppliers=["تاجر العود", "مطبعة العلب"],
        sales_per_day=1.1, qty=(1, 3), credit_share=0.15, bank_share=0.55, purchase_ratio=1.04,
        monthly=[("telecom", "10.000", "bank_transfer")],
        occasional=[("packaging", "5-18", "علب هدايا"), ("marketing", "5-25", "إعلانات"),
                    ("transport", "2-6", "توصيل")],
        capital="500", drawings="80-180", peak_months=(3, 4, 6, 12)),
}


def _omr(baisa: int) -> str:
    return f"{baisa // 1000}.{baisa % 1000:03d}"


def _rng_amount(rng: random.Random, spec: str) -> int:
    a, b = (int(Decimal(x) * 1000) for x in spec.split("-"))
    return rng.randint(a, b) // 50 * 50 or 50


async def generate(ctx: Ctx, category: str, *, months: int = 12) -> int:
    """Generate history for one demo business. Skips if it already has transactions. Returns count created."""
    db = ctx.db
    if not ctx.is_demo:
        raise RuntimeError("demo data may only be generated for is_demo businesses")
    if (await db.execute(select(func.count()).select_from(Transaction).where(
            Transaction.business_id == ctx.business_id))).scalar_one():
        return 0
    prof = PROFILES.get(category, PROFILES["sweets_bakery"])
    rng = random.Random(f"dafter-demo-{category}")  # noqa: S311 - synthetic data, not security sensitive

    from app.finance.catalog import create_product  # local import: avoid cycles

    pids: list[tuple[uuid.UUID, int, int]] = []
    for name, price, cost, cat in prof.products:
        out = await create_product(ctx, ProductIn(name=name, price=price, unit_cost=cost, category=cat,
                                                  kind="service" if cost == "0" else "product"))
        pids.append((out.id, out.price_baisa, out.unit_cost_baisa))
    parties: dict[str, uuid.UUID] = {}
    for n, kind in [(c, "customer") for c in prof.customers] + [(s, "supplier") for s in prof.suppliers]:
        p = Party(business_id=ctx.business_id, kind=kind, name=n, name_normalized=normalize_name(n))
        db.add(p)
        await db.flush()
        parties[n] = p.id
    cats = {c.key: c.id for c in (await db.execute(select(Category).where(
        Category.business_id == ctx.business_id))).scalars() if c.key}
    await db.commit()

    end = today_muscat()
    start = (end.replace(day=1) - timedelta(days=1)).replace(day=1)
    for _ in range(months - 2):
        start = (start - timedelta(days=1)).replace(day=1)
    events: list[tuple[date, int, dict]] = []
    n = 0

    def add(d: date, **body) -> None:
        nonlocal n
        n += 1
        events.append((d, n, body))

    add(start, type="owner_contribution", amount=prof.capital, payment_method="cash", description="رأس مال البداية")
    week_cost = 0
    d = start
    while d <= end:
        season = 1.5 if d.month in prof.peak_months else 1.0
        weekend = 1.3 if d.weekday() in (3, 4) else 1.0
        growth = 1 + (d - start).days / 365 * 0.25
        lam = prof.sales_per_day * season * weekend * growth
        count = sum(1 for _ in range(int(lam * 3)) if rng.random() < lam / max(int(lam * 3), 1))
        for _ in range(count):
            items, sub, cost = [], 0, 0
            for pid, price, ucost in rng.sample(pids, k=min(len(pids), rng.choice([1, 1, 1, 2]))):
                q = rng.randint(*prof.qty)
                items.append({"product_id": str(pid), "quantity": str(q)})
                sub += price * q
                cost += ucost * q
            week_cost += cost
            discount = (sub // 20) // 50 * 50 if sub > 15000 and rng.random() < 0.2 else 0
            r = rng.random()
            body: dict = {"type": "sale", "items": items, "discount": _omr(discount)}
            if r < prof.credit_share:
                cust = rng.choice(prof.customers)
                total = sub - discount
                paid_now = 0 if rng.random() < 0.6 else (total // 3) // 50 * 50
                body |= {"party_id": str(parties[cust]), "payment_method": "cash" if paid_now else "credit",
                         "paid": _omr(paid_now)}
                rest = total - paid_now
                pay_day = d + timedelta(days=rng.randint(5, 45))
                if pay_day <= end and rest > 0:
                    first = rest if rng.random() < 0.6 else (rest // 2) // 50 * 50 or rest
                    add(pay_day, type="customer_payment", amount=_omr(first), party_id=str(parties[cust]),
                        payment_method=rng.choice(["cash", "bank_transfer"]), description="تحصيل دفعة")
                    second_day = pay_day + timedelta(days=rng.randint(7, 30))
                    if first < rest and second_day <= end:
                        add(second_day, type="customer_payment", amount=_omr(rest - first),
                            party_id=str(parties[cust]), payment_method="cash", description="تحصيل باقي المبلغ")
            else:
                body |= {"payment_method": "bank_transfer" if rng.random() < prof.bank_share else "cash"}
            add(d, **body)
            if rng.random() < 0.015 and len(items) == 1 and int(items[0]["quantity"]) > 1 and not discount \
                    and body["payment_method"] != "credit" and "party_id" not in body:
                add(d + timedelta(days=1), type="sale_return", related_n=n, payment_method="cash",
                    items=[{"product_id": items[0]["product_id"], "quantity": "1"}], description="استرجاع منتج")
        if d.weekday() == 5 and week_cost:  # weekly restocking (Saturday)
            amount = int(week_cost * prof.purchase_ratio) // 50 * 50 or 50
            sup = rng.choice(prof.suppliers)
            on_credit = rng.random() < 0.3
            add(d, type="purchase", amount=_omr(amount), party_id=str(parties[sup]),
                payment_method="credit" if on_credit else "cash", paid="0" if on_credit else None,
                description="شراء مواد وبضاعة")
            if on_credit and (pd := d + timedelta(days=rng.randint(10, 35))) <= end:
                add(pd, type="supplier_payment", amount=_omr(amount), party_id=str(parties[sup]),
                    payment_method="bank_transfer", description="سداد للمورد")
            week_cost = 0
        if d.day == 1:
            for key, amount, method in prof.monthly:
                add(d, type="expense", amount=amount, category_id=str(cats[key]), payment_method=method,
                    description="مصروف شهري ثابت")
        if d.day == 28:
            add(d, type="owner_withdrawal", amount=_omr(_rng_amount(rng, prof.drawings)), payment_method="cash",
                description="مصروف البيت")
            bank_fixed = sum(int(Decimal(a) * 1000) for _, a, m in prof.monthly if m == "bank_transfer")
            add(d, type="transfer", amount=_omr(bank_fixed + _rng_amount(rng, "20-80")), payment_method="cash",
                transfer_to="bank_transfer", description="إيداع في البنك")
        if rng.random() < 0.08:
            key, spec, desc = rng.choice(prof.occasional)
            add(d, type="expense", amount=_omr(_rng_amount(rng, spec)), category_id=str(cats[key]),
                payment_method=rng.choice(["cash", "cash", "bank_transfer"]), description=desc)
        if rng.random() < 0.01:
            add(d, type="other_income", amount=_omr(_rng_amount(rng, "5-40")), payment_method="bank_transfer",
                category_id=str(cats["side_services"]), description="دخل إضافي")
        d += timedelta(days=1)

    created_by_n: dict[int, uuid.UUID] = {}
    bal = {"cash": 0, "bank": 0}
    made = 0
    events.sort(key=lambda e: (e[0], e[1]))
    month = None
    for day, i, body in events:
        related_n = body.pop("related_n", None)
        if related_n is not None:
            if related_n not in created_by_n:
                continue
            body["related_id"] = str(created_by_n[related_n])
        if body.get("paid") is None:
            body.pop("paid", None)
        # never spend money the business does not have: switch account, buy on credit, or skip
        if body["type"] in OUTFLOWS and body.get("payment_method") != "credit":
            amt = parse_omr(body["amount"])
            acct = "cash" if body["payment_method"] == "cash" else "bank"
            other = "bank" if acct == "cash" else "cash"
            if bal[acct] < amt:
                if body["type"] in ("purchase", "expense", "supplier_payment") and bal[other] >= amt:
                    body["payment_method"] = "bank_transfer" if other == "bank" else "cash"
                elif body["type"] == "purchase":
                    body |= {"payment_method": "credit", "paid": "0"}
                else:
                    continue
        data = TxnIn(txn_date=day, idempotency_key=f"demo-{ctx.business_id.hex[:8]}-{i}", allow_duplicate=True,
                     **body)
        txn, _ = await create_transaction(ctx, data, source="demo", commit=False)
        created_by_n[i] = txn.id
        made += 1
        for ln in posting.build_lines(type=txn.type, subtotal=txn.subtotal_baisa, discount=txn.discount_baisa,
                                      paid=txn.paid_now_baisa, method=txn.payment_method,
                                      transfer_to=txn.transfer_to):
            if ln.subtype in bal:
                bal[ln.subtype] += ln.debit - ln.credit
        if month != day.month:
            month = day.month
            await db.commit()
    await db.commit()
    by_name = {spec[0]: pid for (pid, _, _), spec in zip(pids, prof.products, strict=True)}
    made += await _story(ctx, category, parties, by_name, bal, end)
    await db.commit()
    return made


# ---------------------------------------------------------------------------------------------------------------
# Demonstration storylines for the three featured judge profiles (fixed amounts, dates relative to today), so the
# guided demo always has something real for the monitor to find. Everything is still created through the normal
# transaction service and tagged source=demo.
FEATURED = ("sweets_bakery", "perfume_incense", "handicrafts")


def _month_start(d: date, back: int) -> date:
    m = d.replace(day=1)
    for _ in range(back):
        m = (m - timedelta(days=1)).replace(day=1)
    return m


async def _story(ctx: Ctx, category: str, parties: dict[str, uuid.UUID],
                 products: dict[str, uuid.UUID], bal: dict[str, int], end: date) -> int:
    from app.models import MonitorSettings

    made = 0

    async def txn(d: date, key: str, **body) -> None:
        nonlocal made
        data = TxnIn(txn_date=d, idempotency_key=f"demo-story-{ctx.business_id.hex[:8]}-{key}", allow_duplicate=True,
                     **body)
        await create_transaction(ctx, data, source="demo", commit=False)
        made += 1

    cats = {c.key: c.id for c in (await ctx.db.execute(select(Category).where(
        Category.business_id == ctx.business_id))).scalars() if c.key}
    if category == "sweets_bakery":
        # Expense increase: packaging ~6 OMR a month, then the supplier raised prices last month (~24.5 OMR).
        for back in range(5, 1, -1):
            await txn(_month_start(end, back).replace(day=10), f"pack-{back}", type="expense", amount="6.000",
                      category_id=str(cats["packaging"]), payment_method="cash", description="علب وأكياس تغليف")
        last = _month_start(end, 1)
        for day, amount, i in ((5, "9.000", 1), (15, "8.500", 2), (24, "7.000", 3)):
            await txn(last.replace(day=day), f"pack-1-{i}", type="expense", amount=amount,
                      category_id=str(cats["packaging"]), payment_method="cash",
                      description="علب تغليف — المورد رفع السعر")
        # Receivable: a wedding order on credit, unpaid for 48 days.
        await txn(end - timedelta(days=48), "wedding", type="sale", party_id=str(parties["قاعة الأفراح"]),
                  items=[{"product_id": str(products["تورتة مناسبات"]), "quantity": "4"}], payment_method="credit",
                  paid="0", description="طلب حفل زواج — آجل")
    elif category == "handicrafts":
        # Receivable: a hotel order of mats on credit, unpaid for 40 days.
        await txn(end - timedelta(days=40), "hotel", type="sale", party_id=str(parties["فندق الواحة"]),
                  items=[{"product_id": str(products["حصير سعف"]), "quantity": "8"}], payment_method="credit",
                  paid="0", description="طلبية فندق الواحة — آجل")
    elif category == "perfume_incense":
        # Cash-flow risk: today most available money went into stock before the Eid season; the owner's
        # low-cash alert threshold is 150 OMR.
        sup = str(parties["تاجر العود"])
        if bal["bank"] > 100_000:
            amount = (bal["bank"] - 25_000) // 1000 * 1000
            await txn(end, "oud-bank", type="purchase", amount=_omr(amount), party_id=sup,
                      payment_method="bank_transfer", description="شراء دهن عود بالجملة استعداداً لموسم الأعياد")
        if bal["cash"] > 100_000:
            amount = (bal["cash"] - 40_000) // 1000 * 1000
            await txn(end, "oud-cash", type="purchase", amount=_omr(amount), party_id=sup, payment_method="cash",
                      description="مواد خام للبخور (دفعة نقدية)")
        await txn(end, "oud-credit", type="purchase", amount="180.000", party_id=sup, payment_method="credit",
                  paid="0", description="باقي طلبية العود — آجل للمورد")
        st = (await ctx.db.execute(select(MonitorSettings).where(
            MonitorSettings.business_id == ctx.business_id))).scalar_one_or_none()
        if st is None:
            st = MonitorSettings(business_id=ctx.business_id)
            ctx.db.add(st)
        st.low_cash_baisa = 150_000
    return made
