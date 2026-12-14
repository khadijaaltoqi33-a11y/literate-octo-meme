"""Aggregations over the ledger for the dashboard and reports. SQL sums integer baisa; all derived figures
come from app.finance.calc (pure, tested)."""

from __future__ import annotations

import uuid
from calendar import monthrange
from dataclasses import asdict
from datetime import date, timedelta
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel
from sqlalchemy import Date, and_, case, cast, exists, func, select

from app.core.errors import AppError
from app.finance.calc import Balances, allocate_proportional, growth_pct, line_total, pct, position, profit_and_loss
from app.finance.deps import Ctx
from app.finance.schemas import ProductStats
from app.finance.transactions import today_muscat
from app.models import (
    Account,
    Category,
    JournalEntry,
    JournalLine,
    OpenItem,
    Party,
    Product,
    Transaction,
    TransactionItem,
)

# Ledger joins carry the business on both sides so the planner uses the per-business date index on entries
# (constant propagation), independently of row-level security.
ENTRY_ON = (JournalEntry.id == JournalLine.entry_id) & (JournalEntry.business_id == JournalLine.business_id)


PeriodKey = Literal["today", "week", "month", "quarter", "year", "custom", "all"]
MONEY = ("cash", "bank")


# --------------------------------------------------------------------------------------------- periods
def _shift_month(d: date, months: int) -> date:
    y, m = divmod(d.month - 1 + months, 12)
    y += d.year
    return date(y, m + 1, min(d.day, monthrange(y, m + 1)[1]))


def resolve_period(key: PeriodKey, date_from: date | None, date_to: date | None,
                   today: date | None = None) -> tuple[date, date, date, date]:
    """Returns (from, to, previous_from, previous_to). Current periods end today; the comparison period is the
    same span of the previous period (e.g. 1-13 Dec vs 1-13 Nov) so growth is like-for-like."""
    t = today or today_muscat()
    if key == "today":
        return t, t, t - timedelta(days=1), t - timedelta(days=1)
    if key == "week":  # week starts on Sunday in Oman
        start = t - timedelta(days=(t.weekday() + 1) % 7)
        return start, t, start - timedelta(days=7), t - timedelta(days=7)
    if key == "month":
        start = t.replace(day=1)
        return start, t, _shift_month(start, -1), _shift_month(t, -1)
    if key == "quarter":
        start = date(t.year, 3 * ((t.month - 1) // 3) + 1, 1)
        return start, t, _shift_month(start, -3), _shift_month(t, -3)
    if key == "year":
        start = date(t.year, 1, 1)
        return start, t, date(t.year - 1, 1, 1), _shift_month(t, -12)
    if key == "all":
        start = date(2000, 1, 1)
        return start, t, start, start
    if date_from is None or date_to is None or date_from > date_to:
        raise AppError(422, "invalid_range", "حدد تاريخ البداية والنهاية بشكل صحيح", "Provide a valid date range")
    if (date_to - date_from).days > 366 * 5:
        raise AppError(422, "range_too_long", "أقصى مدة 5 سنوات", "Maximum range is 5 years")
    span = (date_to - date_from).days + 1
    return date_from, date_to, date_from - timedelta(days=span), date_from - timedelta(days=1)


# --------------------------------------------------------------------------------------------- primitives
async def balances(ctx: Ctx, date_from: date | None, date_to: date) -> Balances:
    q = (select(Account.subtype, func.sum(JournalLine.debit_baisa - JournalLine.credit_baisa))
         .join(Account, Account.id == JournalLine.account_id)
         .join(JournalEntry, ENTRY_ON)
         .where(JournalLine.business_id == ctx.business_id, JournalEntry.entry_date <= date_to)
         .group_by(Account.subtype))
    if date_from is not None:
        q = q.where(JournalEntry.entry_date >= date_from)
    return Balances({s: int(v) for s, v in (await ctx.db.execute(q)).all()})


async def cash_flow(ctx: Ctx, date_from: date, date_to: date, bucket: str | None = None) -> list[tuple]:
    """Cash in/out through cash + bank, excluding internal transfers between them."""
    bucket_col = cast(func.date_trunc(bucket, JournalEntry.entry_date), Date) if bucket else None
    cols = [func.coalesce(func.sum(JournalLine.debit_baisa), 0), func.coalesce(func.sum(JournalLine.credit_baisa), 0)]
    q = (select(*([bucket_col] if bucket_col is not None else []), *cols)
         .join(Account, Account.id == JournalLine.account_id)
         .join(JournalEntry, ENTRY_ON)
         .join(Transaction, Transaction.id == JournalEntry.transaction_id)
         .where(JournalLine.business_id == ctx.business_id, Account.subtype.in_(MONEY), Transaction.type != "transfer",
                Transaction.status == "confirmed",
                JournalEntry.entry_date >= date_from, JournalEntry.entry_date <= date_to))
    if bucket_col is not None:
        q = q.group_by(bucket_col).order_by(bucket_col)
    return [tuple(r) for r in (await ctx.db.execute(q)).all()]


async def product_stats(ctx: Ctx, date_from: date, date_to: date,
                        product_id: uuid.UUID | None = None) -> list[ProductStats]:
    """Per-product quantity, revenue (net of returns and of the pro-rata share of document discounts),
    cost (unit cost snapshot x quantity) and profit, from confirmed sales/returns in the period."""
    tq = select(Transaction.id).where(
        Transaction.business_id == ctx.business_id, Transaction.status == "confirmed",
        Transaction.type.in_(("sale", "sale_return")),
        Transaction.txn_date >= date_from, Transaction.txn_date <= date_to)
    if product_id is not None:
        tq = tq.where(exists().where(TransactionItem.transaction_id == Transaction.id,
                                     TransactionItem.product_id == product_id))
    rows = (await ctx.db.execute(
        select(TransactionItem, Transaction.type, Transaction.discount_baisa, Product.name)
        .join(Transaction, Transaction.id == TransactionItem.transaction_id)
        .outerjoin(Product, Product.id == TransactionItem.product_id)
        .where(TransactionItem.business_id == ctx.business_id, TransactionItem.transaction_id.in_(tq))
        .order_by(TransactionItem.transaction_id, TransactionItem.position))).all()
    by_txn: dict[uuid.UUID, list] = {}
    for r in rows:
        by_txn.setdefault(r[0].transaction_id, []).append(r)
    acc: dict[object, dict] = {}
    for lines in by_txn.values():
        discount = lines[0][2]
        shares = allocate_proportional(discount, [r[0].line_total_baisa for r in lines])
        for (ti, typ, _, pname), share in zip(lines, shares, strict=True):
            if product_id is not None and ti.product_id != product_id:
                continue
            sign = -1 if typ == "sale_return" else 1
            key = ti.product_id or ("_none", ti.description)
            a = acc.setdefault(key, {"product_id": ti.product_id, "name": pname or ti.description, "qty": Decimal(0),
                                     "revenue": 0, "cost": 0, "txns": set()})
            a["qty"] += sign * ti.quantity
            a["revenue"] += sign * (ti.line_total_baisa - share)
            a["cost"] += sign * line_total(ti.unit_cost_baisa, ti.quantity)
            a["txns"].add(ti.transaction_id)
    out = []
    for a in acc.values():
        profit = a["revenue"] - a["cost"]
        out.append(ProductStats(product_id=a["product_id"], name=a["name"], quantity_sold=a["qty"],
                                revenue_baisa=a["revenue"], cost_baisa=a["cost"], profit_baisa=profit,
                                margin_pct=pct(profit, a["revenue"]), transactions=len(a["txns"])))
    return out


# --------------------------------------------------------------------------------------------- dashboard
class DashboardOut(BaseModel):
    period: dict
    previous_period: dict
    pnl: dict
    previous_pnl: dict
    position: dict
    cash_flow: dict
    growth: dict
    monthly: list[dict]
    trend: list[dict]
    trend_bucket: str
    best_selling: list[ProductStats]
    most_profitable: list[ProductStats]
    expense_categories: list[dict]
    receivables_aging: list[dict]
    top_debtors: list[dict]
    top_creditors: list[dict]
    data_quality: dict
    transactions_count: int
    has_data: bool


def _pnl_dict(b: Balances) -> dict:
    d = asdict(profit_and_loss(b))
    return {k: (str(v) if isinstance(v, Decimal) else v) for k, v in d.items()}


async def dashboard(ctx: Ctx, key: PeriodKey, date_from: date | None, date_to: date | None) -> DashboardOut:
    db, bid = ctx.db, ctx.business_id
    f, t, pf, pt = resolve_period(key, date_from, date_to)
    cur, prev = await balances(ctx, f, t), await balances(ctx, pf, pt)
    pos = position(await balances(ctx, None, t))
    pnl, ppnl = profit_and_loss(cur), profit_and_loss(prev)
    ((cin, cout),) = await cash_flow(ctx, f, t) or [(0, 0)]
    cin, cout = int(cin), int(cout)

    # monthly series: 12 months ending with the period's last month
    m_end = t.replace(day=1)
    m_start = _shift_month(m_end, -11)
    month_col = cast(func.date_trunc("month", JournalEntry.entry_date), Date)
    mrows = (await db.execute(
        select(month_col, Account.subtype, func.sum(JournalLine.debit_baisa - JournalLine.credit_baisa))
        .join(Account, Account.id == JournalLine.account_id).join(JournalEntry, ENTRY_ON)
        .where(JournalLine.business_id == bid, JournalEntry.entry_date >= m_start, JournalEntry.entry_date <= t)
        .group_by(month_col, Account.subtype))).all()
    per_month: dict[date, dict[str, int]] = {}
    for m, sub, v in mrows:
        per_month.setdefault(m, {})[sub] = int(v)
    mcash = {r[0]: (int(r[1]), int(r[2])) for r in await cash_flow(ctx, m_start, t, "month")}
    monthly: list[dict] = []
    prev_rev: int | None = None
    for i in range(12):
        m = _shift_month(m_start, i)
        p = profit_and_loss(Balances(per_month.get(m, {})))
        ci, co = mcash.get(m, (0, 0))
        g = growth_pct(p.total_revenue, prev_rev) if prev_rev is not None else None
        monthly.append({"month": m.isoformat()[:7], "revenue_baisa": p.total_revenue, "gross_sales_baisa": p.gross_sales,
                        "expenses_baisa": p.cogs + p.expenses, "net_profit_baisa": p.net_profit,
                        "cash_in_baisa": ci, "cash_out_baisa": co, "growth_pct": _s(g)})
        prev_rev = p.total_revenue

    # cash-flow trend inside the period
    bucket = "day" if (t - f).days <= 62 else "month"
    opening = (await balances(ctx, None, f - timedelta(days=1)))
    running = opening.dr("cash") + opening.dr("bank")
    trend = []
    for b, ci, co in await cash_flow(ctx, f, t, bucket):
        running += int(ci) - int(co)
        trend.append({"bucket": b.isoformat(), "cash_in_baisa": int(ci), "cash_out_baisa": int(co),
                      "net_baisa": int(ci) - int(co), "balance_baisa": running})

    stats = await product_stats(ctx, f, t)
    best = sorted(stats, key=lambda s: (s.quantity_sold, s.revenue_baisa), reverse=True)[:5]
    profitable = sorted(stats, key=lambda s: s.profit_baisa, reverse=True)[:5]

    exp_rows = (await db.execute(
        select(Category.id, Category.name_ar, Category.name_en, func.sum(Transaction.total_baisa))
        .select_from(Transaction).outerjoin(Category, Category.id == Transaction.category_id)
        .where(Transaction.business_id == bid, Transaction.type == "expense", Transaction.status == "confirmed",
               Transaction.txn_date >= f, Transaction.txn_date <= t)
        .group_by(Category.id, Category.name_ar, Category.name_en)
        .order_by(func.sum(Transaction.total_baisa).desc()))).all()
    exp_total = sum(int(r[3]) for r in exp_rows)
    expense_categories = [{"category_id": str(r[0]) if r[0] else None, "name_ar": r[1] or "بدون تصنيف",
                           "name_en": r[2] or "Uncategorised", "total_baisa": int(r[3]),
                           "share_pct": str(pct(int(r[3]), exp_total))} for r in exp_rows]

    # receivables ageing (as of today) and top balances
    age = (today_muscat() - Transaction.txn_date)
    bucket_expr = case((age <= 30, "0-30"), (age <= 60, "31-60"), (age <= 90, "61-90"), else_="90+")
    aging_rows = dict((await db.execute(
        select(bucket_expr, func.sum(OpenItem.outstanding_baisa))
        .join(Transaction, Transaction.id == OpenItem.transaction_id)
        .where(OpenItem.business_id == bid, OpenItem.direction == "receivable", OpenItem.status.in_(("open", "partial")))
        .group_by(bucket_expr))).all())
    aging = [{"bucket": b, "amount_baisa": int(aging_rows.get(b, 0) or 0)} for b in ("0-30", "31-60", "61-90", "90+")]

    async def top(direction: str) -> list[dict]:
        rows = (await db.execute(
            select(Party.id, Party.name, func.sum(OpenItem.outstanding_baisa), func.count())
            .join(Party, Party.id == OpenItem.party_id)
            .where(OpenItem.business_id == bid, OpenItem.direction == direction, OpenItem.status.in_(("open", "partial")))
            .group_by(Party.id, Party.name).order_by(func.sum(OpenItem.outstanding_baisa).desc()).limit(5))).all()
        return [{"party_id": str(r[0]), "name": r[1], "amount_baisa": int(r[2]), "open_items": r[3]} for r in rows]

    # data quality: share of product sales recorded without a unit cost (gross profit would be overstated)
    no_cost = (await db.execute(
        select(func.coalesce(func.sum(TransactionItem.line_total_baisa), 0),
               func.coalesce(func.sum(case((and_(TransactionItem.unit_cost_baisa == 0, Product.kind == "product"),
                                            TransactionItem.line_total_baisa), else_=0)), 0))
        .join(Transaction, Transaction.id == TransactionItem.transaction_id)
        .outerjoin(Product, Product.id == TransactionItem.product_id)
        .where(Transaction.business_id == bid, Transaction.type == "sale", Transaction.status == "confirmed",
               Transaction.txn_date >= f, Transaction.txn_date <= t))).one()
    count = (await db.execute(select(func.count()).select_from(Transaction).where(
        Transaction.business_id == bid, Transaction.status == "confirmed",
        Transaction.txn_date >= f, Transaction.txn_date <= t))).scalar_one()
    any_data = (await db.execute(select(func.count()).select_from(Transaction).where(
        Transaction.business_id == bid))).scalar_one() > 0

    return DashboardOut(
        period={"key": key, "from": f.isoformat(), "to": t.isoformat()},
        previous_period={"from": pf.isoformat(), "to": pt.isoformat()},
        pnl=_pnl_dict(cur), previous_pnl=_pnl_dict(prev),
        position=asdict(pos),
        cash_flow={"cash_in_baisa": cin, "cash_out_baisa": cout, "net_baisa": cin - cout},
        growth={"revenue_pct": _s(growth_pct(pnl.total_revenue, ppnl.total_revenue)),
                "gross_sales_pct": _s(growth_pct(pnl.gross_sales, ppnl.gross_sales)),
                "net_profit_pct": _s(growth_pct(pnl.net_profit, ppnl.net_profit)),
                "expenses_pct": _s(growth_pct(pnl.expenses + pnl.cogs, ppnl.expenses + ppnl.cogs)),
                "monthly_revenue_pct": monthly[-1]["growth_pct"]},
        monthly=monthly, trend=trend, trend_bucket=bucket, best_selling=best, most_profitable=profitable,
        expense_categories=expense_categories, receivables_aging=aging,
        top_debtors=await top("receivable"), top_creditors=await top("payable"),
        data_quality={"product_sales_baisa": int(no_cost[0]), "sales_without_cost_baisa": int(no_cost[1]),
                      "sales_without_cost_pct": _s(pct(int(no_cost[1]), int(no_cost[0])))},
        transactions_count=count, has_data=any_data)


def _s(v: Decimal | None) -> str | None:
    return str(v) if v is not None else None


async def ledger_check(ctx: Ctx) -> dict:
    """Integrity check: total debits = total credits, and every entry balances."""
    tot = (await ctx.db.execute(select(func.coalesce(func.sum(JournalLine.debit_baisa), 0),
                                       func.coalesce(func.sum(JournalLine.credit_baisa), 0))
                                .where(JournalLine.business_id == ctx.business_id))).one()
    unbalanced = (await ctx.db.execute(
        select(func.count()).select_from(
            select(JournalLine.entry_id).where(JournalLine.business_id == ctx.business_id)
            .group_by(JournalLine.entry_id)
            .having(func.sum(JournalLine.debit_baisa) != func.sum(JournalLine.credit_baisa)).subquery()))).scalar_one()
    ar = (await balances(ctx, None, date(9999, 12, 31))).dr("receivable")
    open_ar = (await ctx.db.execute(select(func.coalesce(func.sum(OpenItem.outstanding_baisa), 0)).where(
        OpenItem.business_id == ctx.business_id, OpenItem.direction == "receivable"))).scalar_one()
    return {"debit_baisa": int(tot[0]), "credit_baisa": int(tot[1]), "balanced": tot[0] == tot[1] and unbalanced == 0,
            "unbalanced_entries": unbalanced, "receivable_ledger_baisa": ar, "receivable_open_items_baisa": int(open_ar),
            "receivables_reconciled": ar == int(open_ar)}
