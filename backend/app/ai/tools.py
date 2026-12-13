"""Tool registry for the DAFTER agent.

Rules enforced here, whatever asks for a tool (the rules engine or an LLM):
* allow-list: only tools registered below exist; anything else is denied and logged;
* every input is a Pydantic model (extra fields forbidden, bounded values);
* `business_id` and the user come from the authenticated session (Ctx), never from tool input. The DB session
  is already switched to that tenant, so PostgreSQL RLS applies to every query a tool runs;
* role check (owner / member) before execution;
* write tools never write: they return a *proposal* that becomes a pending action, saved only after the user
  presses "confirm" (POST /ai/actions/{id}/confirm). There is no tool that runs SQL, shell or HTTP.
"""

from __future__ import annotations

import time
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import func, select

from app.ai import agents
from app.ai.nlu.normalize import stem
from app.core.errors import AppError
from app.core.logging import log
from app.core.money import format_omr, parse_omr
from app.core.text import clean_text, normalize_name
from app.finance import calc, catalog, reports
from app.finance import transactions as svc
from app.finance.deps import Ctx
from app.finance.schemas import TxnIn
from app.intel import insights
from app.models import AIToolExecution, Category, Party, Transaction

D = Decimal
PeriodName = Literal["today", "yesterday", "week", "last_week", "month", "last_month", "quarter", "year", "all"]


class ToolDenied(Exception):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


# ============================================================================================ periods
def period_range(name: str | None) -> tuple[str, date, date]:
    """Map a spoken period to (label, from, to). Defaults to the current month."""
    t = svc.today_muscat()
    name = name or "month"
    if name == "yesterday":
        y = t - timedelta(days=1)
        return name, y, y
    if name == "last_week":
        start = t - timedelta(days=(t.weekday() + 1) % 7) - timedelta(days=7)
        return name, start, start + timedelta(days=6)
    if name == "last_month":
        first = t.replace(day=1)
        end = first - timedelta(days=1)
        return name, end.replace(day=1), end
    if name not in ("today", "week", "month", "quarter", "year", "all"):
        name = "month"
    f, to, _, _ = reports.resolve_period(name, None, None)  # type: ignore[arg-type]
    return name, f, to


async def dashboard_dict(ctx: Ctx, period: str | None) -> dict:
    name, f, t = period_range(period)
    if name in ("yesterday", "last_week", "last_month"):
        d = await reports.dashboard(ctx, "custom", f, t)
    else:
        d = await reports.dashboard(ctx, name, None, None)  # type: ignore[arg-type]
    out = d.model_dump(mode="json")
    out["period"]["key"] = name
    return out


# ============================================================================================ matching
async def match_product(ctx: Ctx, mention: str | None) -> dict | None:
    """Exact name/alias first, then whole-word stem containment. Returns the product (as dict) or None."""
    if not mention:
        return None
    m = normalize_name(mention)
    m_stems = {stem(w) for w in m.split()} - {""}
    products = [p.model_dump() for p in await catalog.list_products(ctx, None, None, False)]
    best, best_score = None, 0
    for p in products:
        names = [normalize_name(p["name"])] + [normalize_name(a) for a in p["aliases"]]
        for n in names:
            if n == m or n.removeprefix("ال") == m.removeprefix("ال"):
                return p
            n_stems = {stem(w) for w in n.split()} - {""}
            common = len(m_stems & n_stems)
            if common and (n_stems <= m_stems or m_stems <= n_stems):
                score = common * 10 - abs(len(n_stems) - len(m_stems))
                if score > best_score:
                    best, best_score = p, score
    return best


async def match_party(ctx: Ctx, name: str | None) -> Party | None:
    if not name:
        return None
    norm = normalize_name(name)
    rows = list((await ctx.db.execute(select(Party).where(
        Party.business_id == ctx.business_id, Party.archived_at.is_(None)))).scalars())
    for p in rows:
        if p.name_normalized == norm:
            return p
    for p in rows:  # "ام احمد" vs "ام احمد البلوشي"
        if p.name_normalized.startswith(norm + " ") or norm.startswith(p.name_normalized + " "):
            return p
    return None


async def category_by_key(ctx: Ctx, key: str | None) -> Category | None:
    if not key:
        return None
    return (await ctx.db.execute(select(Category).where(
        Category.business_id == ctx.business_id, Category.key == key))).scalar_one_or_none()


# ============================================================================================ proposals
class Draft(Strict):
    """A transaction draft, from the rules engine, an LLM (after guardrails) or the user's edits on the card."""
    type: Literal["sale", "purchase", "expense", "customer_payment", "supplier_payment", "sale_return",
                  "owner_contribution", "owner_withdrawal", "other_income"]
    product: str | None = Field(None, max_length=120)
    quantity: str | None = Field(None, max_length=20)
    unit_price: str | None = Field(None, max_length=20)
    total: str | None = Field(None, max_length=20)
    discount: str | None = Field(None, max_length=20)
    paid: str | None = Field(None, max_length=20)
    payment_method: Literal["cash", "bank_transfer", "credit"] | None = None
    party: str | None = Field(None, max_length=120)
    category: str | None = Field(None, max_length=30)
    date_ref: Literal["today", "yesterday", "day_before"] | None = None
    txn_date: date | None = None
    description: str = Field("", max_length=500)
    assumptions: list[str] = Field(default_factory=list, max_length=10)


@dataclass
class Proposal:
    payload: dict          # TxnIn without idempotency_key
    preview: dict          # card data (code-computed)


class ProposalError(Exception):
    def __init__(self, code: str, message_ar: str, message_en: str, ask: str | None = None) -> None:
        super().__init__(code)
        self.code, self.message_ar, self.message_en, self.ask = code, message_ar, message_en, ask


def _txn_date(d: Draft) -> date:
    if d.txn_date:
        return d.txn_date
    return svc.today_muscat() - timedelta(days={"yesterday": 1, "day_before": 2}.get(d.date_ref or "", 0))


async def build_proposal(ctx: Ctx, d: Draft) -> Proposal:
    """Turn a draft into a validated TxnIn payload and a preview computed by the real posting engine (dry run
    inside a savepoint that is always rolled back: nothing is saved here)."""
    t = d.type
    product = await match_product(ctx, d.product) if t in ("sale", "purchase", "sale_return") else None
    party = await match_party(ctx, d.party)
    payload: dict = {"type": t, "txn_date": _txn_date(d).isoformat(),
                     "description": clean_text(d.description or "", 500)}
    try:
        qty = D(d.quantity) if d.quantity else None
        unit = parse_omr(d.unit_price) if d.unit_price else None
        total = parse_omr(d.total) if d.total else None
        paid = parse_omr(d.paid) if d.paid is not None else None
        discount = parse_omr(d.discount) if d.discount else 0
    except Exception as e:  # noqa: BLE001 - MoneyError / InvalidOperation: user-facing validation
        raise ProposalError("invalid_amount", "أحد المبالغ غير صالح", "One of the amounts is invalid") from e
    if any(v is not None and v < 0 for v in (unit, total, paid, discount)):
        raise ProposalError("invalid_amount", "المبالغ لا تكون سالبة", "Amounts cannot be negative")
    if qty is not None and qty <= 0:
        raise ProposalError("invalid_quantity", "الكمية يجب أن تكون أكبر من صفر", "Quantity must be positive")

    if t in ("sale", "purchase", "sale_return"):
        if qty is None:
            qty = D(1)
        if unit is None and total is not None:
            unit_exact = D(total + discount) / qty
            if unit_exact != unit_exact.to_integral_value():
                raise ProposalError("unit_price_unclear", "كم سعر الوحدة بالضبط؟", "What is the exact unit price?",
                                    ask="unit_price")
            unit = int(unit_exact)
        if unit is None and product is None:
            raise ProposalError("amount_missing", "كم المبلغ؟", "How much was it?", ask="amount")
        item: dict = {"quantity": format(qty.normalize(), "f"),
                      "description": clean_text(d.product or ("" if product else _default_desc(t)), 200)}
        if product:
            item["product_id"] = str(product["id"])
        if unit is not None:
            item["unit_price"] = format_omr(unit)
        payload["items"] = [item]
        payload["discount"] = format_omr(discount)
    else:
        if total is None:
            raise ProposalError("amount_missing", "كم المبلغ؟", "How much was it?", ask="amount")
        payload["amount"] = format_omr(total)
    if paid is not None:
        payload["paid"] = format_omr(paid)
    payload["payment_method"] = "credit" if paid == 0 else (
        d.payment_method if d.payment_method in ("cash", "bank_transfer") else "cash")
    if party is not None:
        payload["party_id"] = str(party.id)
    elif d.party:
        payload["party_name"] = clean_text(d.party, 120)
    if t == "expense":
        key = d.category if d.category and d.category not in ("raw_materials", "goods") else (
            "supplies" if d.category in ("raw_materials", "goods") else "other_expense")
        cat = await category_by_key(ctx, key)
        if cat:
            payload["category_id"] = str(cat.id)
    if t in ("customer_payment", "supplier_payment") and party is None:
        raise ProposalError("party_unknown", "من هو العميل/المورد؟ لم أجده في سجلاتك.",
                            "Which customer/supplier? I could not find them in your records.", ask="party")

    preview = await dry_run(ctx, payload)
    preview.update({
        "product_mention": d.product, "product_matched": bool(product),
        "product_name": product["name"] if product else (d.product or None),
        "party_new": party is None and bool(d.party),
        "category_key": d.category, "assumptions": d.assumptions,
    })
    if t == "purchase":
        preview["notes"] = preview.get("notes", []) + ["purchase_to_inventory"]
    return Proposal(payload=payload, preview=preview)


def _default_desc(t: str) -> str:
    return {"sale": "مبيعات", "purchase": "مشتريات", "sale_return": "مرتجع"}.get(t, "")


async def dry_run(ctx: Ctx, payload: dict) -> dict:
    """Run the real create_transaction inside a savepoint, read the computed figures, then roll back."""
    try:
        data = TxnIn(**payload, idempotency_key=f"preview:{uuid.uuid4().hex}")
    except ValidationError as e:
        raise ProposalError("invalid_values", "بعض القيم غير صالحة", "Some values are invalid") from e
    sp = await ctx.db.begin_nested()
    notes: list[str] = []
    try:
        try:
            txn, _ = await svc.create_transaction(ctx, data, source="agent_text", commit=False)
        except AppError as e:
            if e.code == "possible_duplicate":
                notes.append("possible_duplicate")
                data = data.model_copy(update={"allow_duplicate": True})
                txn, _ = await svc.create_transaction(ctx, data, source="agent_text", commit=False)
            else:
                raise
        out = {"type": txn.type, "txn_date": txn.txn_date.isoformat(), "subtotal_baisa": txn.subtotal_baisa,
               "discount_baisa": txn.discount_baisa, "total_baisa": txn.total_baisa,
               "paid_baisa": txn.paid_now_baisa, "outstanding_baisa": txn.total_baisa - txn.paid_now_baisa
               if txn.type in ("sale", "purchase", "expense", "other_income") else 0,
               "payment_method": txn.payment_method, "notes": notes}
        items = payload.get("items") or []
        if items:
            out["quantity"] = items[0]["quantity"]
            out["unit_price_baisa"] = txn.subtotal_baisa if D(items[0]["quantity"]) == 0 else int(
                (D(txn.subtotal_baisa) / D(items[0]["quantity"])).to_integral_value())
        party_name = None
        if txn.party_id:
            party_name = (await ctx.db.execute(select(Party.name).where(Party.id == txn.party_id))).scalar_one()
        out["party_name"] = party_name or payload.get("party_name")
        if txn.category_id:
            c = (await ctx.db.execute(select(Category.name_ar, Category.name_en).where(
                Category.id == txn.category_id))).one()
            out["category_name_ar"], out["category_name_en"] = c[0], c[1]
    except AppError as e:
        await sp.rollback()
        raise ProposalError(e.code, e.message_ar, e.message_en,
                            ask="unit_price" if e.code == "price_required" else None) from e
    await sp.rollback()
    if "possible_duplicate" in notes:
        payload["allow_duplicate"] = True
    return out


# ============================================================================================ read tools
class PeriodIn(Strict):
    period: PeriodName | None = None


class ProductIn(Strict):
    product: str | None = Field(None, max_length=120)


class PriceIn(Strict):
    product: str | None = Field(None, max_length=120)
    unit_cost: str | None = Field(None, max_length=20)
    margin_pct: str = Field("30", max_length=5)


class ListIn(Strict):
    period: PeriodName | None = None
    limit: int = Field(10, ge=1, le=50)


async def t_summary(ctx: Ctx, a: PeriodIn) -> dict:
    return agents.summary_card(await dashboard_dict(ctx, a.period))


async def t_profit(ctx: Ctx, a: PeriodIn) -> dict:
    d = await dashboard_dict(ctx, a.period)
    return {"kind": "profit", "period": d["period"], "pnl": d["pnl"], "growth": d["growth"]}


async def t_sales(ctx: Ctx, a: ListIn) -> dict:
    _, f, t = period_range(a.period)
    page = await svc.list_transactions(ctx, svc.TxnFilters(types=["sale"], status="confirmed", date_from=f, date_to=t),
                                       a.limit, 0)
    return {"kind": "list", "list": "sales", "period": {"key": a.period or "month", "from": f.isoformat(),
                                                        "to": t.isoformat()},
            "count": page.total, "sum_baisa": page.sum_total_baisa,
            "rows": [{"id": str(r.id), "seq": r.seq, "date": r.txn_date.isoformat(), "label": r.product_name or
                      r.description or "", "party": r.party_name, "total_baisa": r.total_baisa,
                      "outstanding_baisa": r.outstanding_baisa} for r in page.items]}


async def t_expenses(ctx: Ctx, a: PeriodIn) -> dict:
    d = await dashboard_dict(ctx, a.period)
    return {"kind": "expenses", "period": d["period"], "total_baisa": d["pnl"]["expenses"],
            "cogs_baisa": d["pnl"]["cogs"], "categories": d["expense_categories"]}


async def _open(ctx: Ctx, direction: str) -> dict:
    items = await catalog.open_items(ctx, direction, None)
    by: dict[str, dict] = {}
    for o in items:
        e = by.setdefault(str(o.party_id), {"party_id": str(o.party_id), "name": o.party_name, "amount_baisa": 0,
                                            "items": 0, "oldest_days": 0})
        e["amount_baisa"] += o.outstanding_baisa
        e["items"] += 1
        e["oldest_days"] = max(e["oldest_days"], o.age_days)
    rows = sorted(by.values(), key=lambda r: r["amount_baisa"], reverse=True)
    return {"kind": "list", "list": "receivables" if direction == "receivable" else "payables",
            "sum_baisa": sum(r["amount_baisa"] for r in rows), "count": len(rows), "rows": rows[:20]}


async def t_receivables(ctx: Ctx, a: Strict) -> dict:  # noqa: ARG001
    return await _open(ctx, "receivable")


async def t_payables(ctx: Ctx, a: Strict) -> dict:  # noqa: ARG001
    return await _open(ctx, "payable")


async def t_product_cost(ctx: Ctx, a: ProductIn) -> dict:
    p = await match_product(ctx, a.product)
    if p is None:
        return {"kind": "product_cost", "status": "not_found", "mention": a.product}
    return {"kind": "product_cost", "status": "ok", "product_id": str(p["id"]), "name": p["name"],
            "price_baisa": p["price_baisa"], "unit_cost_baisa": p["unit_cost_baisa"],
            "unit_margin_baisa": p["unit_margin_baisa"],
            "unit_margin_pct": str(p["unit_margin_pct"]) if p["unit_margin_pct"] is not None else None}


async def t_selling_price(ctx: Ctx, a: PriceIn) -> dict:
    p = await match_product(ctx, a.product) if a.product else None
    cost = parse_omr(a.unit_cost) if a.unit_cost else (p["unit_cost_baisa"] if p else 0)
    if cost <= 0:
        return {"kind": "pricing", "status": "need_cost", "name": p["name"] if p else a.product,
                "product_id": str(p["id"]) if p else None}
    res = calc.pricing(calc.PricingInput(raw_materials=cost, quantity=D(1), margin_pct=D(a.margin_pct)))
    return {"kind": "pricing", "status": "ok", "name": p["name"] if p else a.product,
            "product_id": str(p["id"]) if p else None, "unit_cost_baisa": cost,
            "current_price_baisa": p["price_baisa"] if p else None, "break_even_baisa": res.break_even_price,
            "margin_pct": a.margin_pct, "suggested_baisa": res.suggested.price,
            "scenarios": [{"margin_pct": str(m), "price_baisa": o.price, "profit_per_unit_baisa": o.profit_per_unit}
                          for m, o in res.scenarios]}


async def t_products(ctx: Ctx, a: PeriodIn) -> dict:
    d = await dashboard_dict(ctx, a.period)
    return {"kind": "products", "period": d["period"], "best_selling": d["best_selling"],
            "most_profitable": d["most_profitable"]}


async def t_report(ctx: Ctx, a: PeriodIn) -> dict:
    d = await dashboard_dict(ctx, a.period)
    card = agents.summary_card(d)
    name, f, t = period_range(a.period)
    q = f"period={name}" if name not in ("yesterday", "last_week", "last_month") else \
        f"period=custom&date_from={f.isoformat()}&date_to={t.isoformat()}"
    card.update({"kind": "report", "pdf_url": f"/api/v1/businesses/{ctx.business_id}/reports/pdf?{q}",
                 "best_selling": d["best_selling"][:3], "expense_categories": d["expense_categories"][:3]})
    return card


async def t_trends(ctx: Ctx, a: PeriodIn) -> dict:
    return agents.trends_card(await dashboard_dict(ctx, "year" if a.period in (None, "month") else a.period))


async def t_forecast(ctx: Ctx, a: Strict) -> dict:  # noqa: ARG001
    return await insights.cash_forecast_card(ctx)


async def t_status(ctx: Ctx, a: PeriodIn) -> dict:
    return await insights.business_status(ctx, await dashboard_dict(ctx, a.period))


async def t_drivers(ctx: Ctx, a: PeriodIn) -> dict:
    return await insights.profit_drivers(ctx, await dashboard_dict(ctx, a.period))


async def t_reduce(ctx: Ctx, a: Strict) -> dict:  # noqa: ARG001
    return await insights.expense_reduction(ctx)


async def t_price_review(ctx: Ctx, a: ProductIn) -> dict:
    p = await match_product(ctx, a.product) if a.product else None
    return await insights.price_review(ctx, str(p["id"]) if p else None)


async def t_liquidity(ctx: Ctx, a: Strict) -> dict:  # noqa: ARG001
    return await insights.liquidity(ctx)


async def t_risks(ctx: Ctx, a: PeriodIn) -> dict:
    return agents.risks_card(await dashboard_dict(ctx, a.period))


async def t_opportunities(ctx: Ctx, a: PeriodIn) -> dict:
    d = await dashboard_dict(ctx, a.period or "quarter")
    products = [p.model_dump() for p in await catalog.list_products(ctx, None, None, False)]
    return agents.opportunities_card(d, products)


async def t_financing(ctx: Ctx, a: Strict) -> dict:  # noqa: ARG001
    d = await dashboard_dict(ctx, "year")
    months = (await ctx.db.execute(select(func.count(func.distinct(func.date_trunc("month", Transaction.txn_date))))
                                   .where(Transaction.business_id == ctx.business_id,
                                          Transaction.status == "confirmed"))).scalar_one()
    return agents.financing_card(d, int(months))


async def t_propose(ctx: Ctx, a: Draft) -> dict:
    p = await build_proposal(ctx, a)
    return {"kind": "proposal", "payload": p.payload, "preview": p.preview}


# ============================================================================================ registry
@dataclass(frozen=True)
class Tool:
    name: str
    input: type[BaseModel]
    handler: Callable[[Ctx, BaseModel], Awaitable[dict]]
    roles: tuple[str, ...]
    side_effect: Literal["none", "proposal"]
    agent: str
    description: str


class EmptyIn(Strict):
    pass


ALL = ("owner", "member")
_TOOLS = [
    Tool("record_sale", Draft, t_propose, ALL, "proposal", "transactions", "Propose a sale (needs confirmation)"),
    Tool("record_expense", Draft, t_propose, ALL, "proposal", "transactions", "Propose an expense"),
    Tool("record_purchase", Draft, t_propose, ALL, "proposal", "transactions", "Propose a purchase"),
    Tool("record_payment", Draft, t_propose, ALL, "proposal", "transactions", "Propose a customer/supplier payment"),
    Tool("record_other", Draft, t_propose, ALL, "proposal", "transactions", "Propose a return / owner movement"),
    Tool("get_financial_summary", PeriodIn, t_summary, ALL, "none", "analysis", "KPIs for a period"),
    Tool("get_sales_history", ListIn, t_sales, ALL, "none", "analysis", "Recent sales"),
    Tool("get_expenses", PeriodIn, t_expenses, ALL, "none", "analysis", "Expenses by category"),
    Tool("calculate_profit", PeriodIn, t_profit, ALL, "none", "analysis", "Profit and loss"),
    Tool("calculate_product_cost", ProductIn, t_product_cost, ALL, "none", "pricing", "Product unit cost/margin"),
    Tool("calculate_selling_price", PriceIn, t_selling_price, ALL, "none", "pricing", "Price for a target margin"),
    Tool("get_receivables", EmptyIn, t_receivables, ALL, "none", "analysis", "Who owes the business"),
    Tool("get_payables", EmptyIn, t_payables, ALL, "none", "analysis", "What the business owes"),
    Tool("generate_financial_report", PeriodIn, t_report, ("owner",), "none", "report", "Period report + PDF link"),
    Tool("get_product_performance", PeriodIn, t_products, ALL, "none", "analysis", "Best sellers / most profitable"),
    Tool("get_business_trends", PeriodIn, t_trends, ALL, "none", "analysis", "Monthly trend"),
    Tool("forecast_cash_flow", EmptyIn, t_forecast, ALL, "none", "forecast", "3-month cash projection (Phase 4 engine)"),
    Tool("business_status", PeriodIn, t_status, ALL, "none", "analysis", "Period status + health + open alerts"),
    Tool("explain_profit_change", PeriodIn, t_drivers, ALL, "none", "analysis", "Why profit changed (exact decomposition)"),
    Tool("expense_reduction", EmptyIn, t_reduce, ALL, "none", "analysis", "Largest / rising expense lines"),
    Tool("price_review", ProductIn, t_price_review, ALL, "none", "pricing", "Price vs cost and target margin (read-only)"),
    Tool("liquidity_check", EmptyIn, t_liquidity, ALL, "none", "forecast", "Cash cover and shortfall risk"),
    Tool("detect_risks", PeriodIn, t_risks, ALL, "none", "risk", "Rule-based risk checks"),
    Tool("find_opportunities", PeriodIn, t_opportunities, ALL, "none", "opportunity", "Improvement ideas"),
    Tool("financing_readiness", EmptyIn, t_financing, ("owner",), "none", "financing", "Preliminary indicator"),
]
REGISTRY: dict[str, Tool] = {t.name: t for t in _TOOLS}


async def run_tool(ctx: Ctx, name: str, args: dict, *, message_id: uuid.UUID | None = None) -> dict:
    """The only way the agent touches business data. Logs every call (args are validated data, never secrets)."""
    t0 = time.monotonic()
    tool = REGISTRY.get(name)
    status, summary = "ok", {}
    try:
        if tool is None:
            status = "denied"
            log.warning("ai_tool_unknown", tool=name)
            raise ToolDenied("unknown_tool")
        if ctx.member_role not in tool.roles:
            status = "denied"
            raise ToolDenied("role_not_allowed")
        try:
            parsed = tool.input(**args)
        except ValidationError as e:
            status = "rejected"
            raise ToolDenied("invalid_arguments") from e
        try:
            result = await tool.handler(ctx, parsed)
        except ProposalError:
            status = "rejected"
            raise
        except AppError:
            status = "error"
            raise
        summary = {"kind": result.get("kind"), "status": result.get("status")}
        return result
    finally:
        try:
            ctx.db.add(AIToolExecution(business_id=ctx.business_id, message_id=message_id, tool_name=name[:60],
                                       args=_safe_args(args), result_summary=summary, status=status,
                                       duration_ms=int((time.monotonic() - t0) * 1000)))
        except Exception:  # noqa: BLE001 - logging must never break the request
            log.warning("ai_tool_log_failed", tool=name)


def _safe_args(args: dict) -> dict:
    out = {}
    for k, v in list(args.items())[:20]:
        if isinstance(v, str | int | bool) or v is None:
            out[str(k)[:40]] = v if not isinstance(v, str) else v[:200]
        elif isinstance(v, date):
            out[str(k)[:40]] = v.isoformat()
        elif isinstance(v, list):
            out[str(k)[:40]] = [str(x)[:40] for x in v[:10]]
    return out
