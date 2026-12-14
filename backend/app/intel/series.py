"""Monthly history built from the ledger (actual records only; demo businesses are synthetic and labelled).

Months run from the first month with any confirmed transaction to the last COMPLETE month (the current month is
partial and is reported separately as `current_month`). Interior months with no activity are real zeros.
"""

from __future__ import annotations

import uuid
from calendar import monthrange
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from sqlalchemy import Date, and_, case, cast, func, select

from app.finance.calc import Balances, line_total, profit_and_loss
from app.finance.deps import Ctx
from app.finance.reports import _shift_month, cash_flow
from app.finance.transactions import today_muscat
from app.models import Account, Category, JournalEntry, JournalLine, Product, Transaction, TransactionItem

# Ledger joins carry the business on both sides so the planner uses the per-business date index on entries
# (constant propagation), independently of row-level security.
ENTRY_ON = (JournalEntry.id == JournalLine.entry_id) & (JournalEntry.business_id == JournalLine.business_id)



@dataclass
class Month:
    month: str                     # YYYY-MM
    revenue: int = 0
    gross_sales: int = 0
    cogs: int = 0
    opex: int = 0
    net_profit: int = 0
    cash_in: int = 0
    cash_out: int = 0
    product_sales: int = 0
    sales_without_cost: int = 0
    transactions: int = 0
    categories: dict[str, int] = field(default_factory=dict)   # expense category key -> baisa

    @property
    def expenses(self) -> int:
        return self.cogs + self.opex

    @property
    def net_cash(self) -> int:
        return self.cash_in - self.cash_out

    def as_dict(self) -> dict:
        return {"month": self.month, "revenue_baisa": self.revenue, "expenses_baisa": self.expenses,
                "cogs_baisa": self.cogs, "opex_baisa": self.opex, "net_profit_baisa": self.net_profit,
                "cash_in_baisa": self.cash_in, "cash_out_baisa": self.cash_out, "net_cash_baisa": self.net_cash,
                "transactions": self.transactions}


@dataclass
class History:
    months: list[Month]            # complete months only
    current: Month                 # current partial month
    today: date
    first_record: date | None
    category_names: dict[str, tuple[str, str]] = field(default_factory=dict)   # key -> (ar, en)

    @property
    def n(self) -> int:
        return len(self.months)

    def series(self, attr: str) -> list[int]:
        return [getattr(m, attr) for m in self.months]

    def labels(self) -> list[str]:
        return [m.month for m in self.months]

    def until(self, month: str) -> History:
        """History truncated to months <= `month` (used for 'as of' health history)."""
        ms = [m for m in self.months if m.month <= month]
        return History(ms, Month(month), self.today, self.first_record, self.category_names)


def ym(d: date) -> str:
    return d.isoformat()[:7]


def month_end(m: str) -> date:
    y, mo = int(m[:4]), int(m[5:7])
    return date(y, mo, monthrange(y, mo)[1])


def current_month_fraction(today: date) -> Decimal:
    """Share of the current month still ahead (today counts as elapsed)."""
    days = monthrange(today.year, today.month)[1]
    return Decimal(days - today.day) / Decimal(days)


async def build_history(ctx: Ctx, today: date | None = None, max_months: int = 36) -> History:
    db, bid = ctx.db, ctx.business_id
    t = today or today_muscat()
    cur_start = t.replace(day=1)
    first = (await db.execute(select(func.min(Transaction.txn_date)).where(
        Transaction.business_id == bid, Transaction.status == "confirmed"))).scalar_one()
    start = max(first.replace(day=1), _shift_month(cur_start, -max_months)) if first else cur_start
    month_col = cast(func.date_trunc("month", JournalEntry.entry_date), Date)

    rows = (await db.execute(
        select(month_col, Account.subtype, func.sum(JournalLine.debit_baisa - JournalLine.credit_baisa))
        .join(Account, Account.id == JournalLine.account_id).join(JournalEntry, ENTRY_ON)
        .where(JournalLine.business_id == bid, JournalEntry.entry_date >= start, JournalEntry.entry_date <= t)
        .group_by(month_col, Account.subtype))).all()
    per: dict[str, dict[str, int]] = {}
    for m, sub, v in rows:
        per.setdefault(ym(m), {})[sub] = int(v)
    cash = {ym(b): (int(i), int(o)) for b, i, o in await cash_flow(ctx, start, t, "month")}

    tmonth = cast(func.date_trunc("month", Transaction.txn_date), Date)
    counts = dict((ym(m), c) for m, c in (await db.execute(
        select(tmonth, func.count()).where(Transaction.business_id == bid, Transaction.status == "confirmed",
                                           Transaction.txn_date >= start, Transaction.txn_date <= t)
        .group_by(tmonth))).all())
    cat_rows = (await db.execute(
        select(tmonth, Category.id, Category.key, Category.name_ar, Category.name_en, func.sum(Transaction.total_baisa))
        .select_from(Transaction).outerjoin(Category, Category.id == Transaction.category_id)
        .where(Transaction.business_id == bid, Transaction.type == "expense", Transaction.status == "confirmed",
               Transaction.txn_date >= start, Transaction.txn_date <= t)
        .group_by(tmonth, Category.id, Category.key, Category.name_ar, Category.name_en))).all()
    names: dict[str, tuple[str, str]] = {}
    cats: dict[str, dict[str, int]] = {}
    for m, cid, key, ar, en, v in cat_rows:
        k = key or (f"c:{cid}" if cid else "uncategorised")
        names[k] = (ar or "بدون تصنيف", en or "Uncategorised")
        cats.setdefault(ym(m), {})[k] = cats.get(ym(m), {}).get(k, 0) + int(v)
    nc = (await db.execute(
        select(tmonth, func.coalesce(func.sum(TransactionItem.line_total_baisa), 0),
               func.coalesce(func.sum(case((and_(TransactionItem.unit_cost_baisa == 0, Product.kind == "product"),
                                            TransactionItem.line_total_baisa), else_=0)), 0))
        .join(Transaction, Transaction.id == TransactionItem.transaction_id)
        .outerjoin(Product, Product.id == TransactionItem.product_id)
        .where(Transaction.business_id == bid, Transaction.type == "sale", Transaction.status == "confirmed",
               Transaction.txn_date >= start, Transaction.txn_date <= t)
        .group_by(tmonth))).all()
    nocost = {ym(m): (int(a), int(b)) for m, a, b in nc}

    def build(m: str) -> Month:
        p = profit_and_loss(Balances(per.get(m, {})))
        ci, co = cash.get(m, (0, 0))
        ps, wc = nocost.get(m, (0, 0))
        return Month(m, revenue=p.total_revenue, gross_sales=p.gross_sales, cogs=p.cogs, opex=p.expenses,
                     net_profit=p.net_profit, cash_in=ci, cash_out=co, product_sales=ps, sales_without_cost=wc,
                     transactions=counts.get(m, 0), categories=cats.get(m, {}))

    months: list[Month] = []
    m = start
    while m < cur_start:
        months.append(build(ym(m)))
        m = _shift_month(m, 1)
    return History(months, build(ym(cur_start)), t, first, names)


async def product_monthly_quantities(ctx: Ctx, start: date, end: date) -> dict[uuid.UUID, dict]:
    """Net quantity sold per product per month (sales - returns), confirmed only."""
    tmonth = cast(func.date_trunc("month", Transaction.txn_date), Date)
    sign = case((Transaction.type == "sale_return", -1), else_=1)
    rows = (await ctx.db.execute(
        select(TransactionItem.product_id, Product.name, Product.price_baisa, Product.unit_cost_baisa, tmonth,
               func.sum(sign * TransactionItem.quantity),
               func.sum(sign * TransactionItem.line_total_baisa))
        .join(Transaction, Transaction.id == TransactionItem.transaction_id)
        .join(Product, Product.id == TransactionItem.product_id)
        .where(TransactionItem.business_id == ctx.business_id, Transaction.status == "confirmed",
               Transaction.type.in_(("sale", "sale_return")), Product.kind == "product",
               Transaction.txn_date >= start, Transaction.txn_date <= end)
        .group_by(TransactionItem.product_id, Product.name, Product.price_baisa, Product.unit_cost_baisa, tmonth))).all()
    out: dict[uuid.UUID, dict] = {}
    for pid, name, price, cost, m, qty, rev in rows:
        p = out.setdefault(pid, {"name": name, "price_baisa": price, "unit_cost_baisa": cost, "qty": {}, "revenue": {}})
        p["qty"][ym(m)] = Decimal(qty)
        p["revenue"][ym(m)] = int(rev)
    return out


def unit_profit(price_baisa: int, unit_cost_baisa: int) -> int:
    return line_total(price_baisa, Decimal(1)) - unit_cost_baisa
