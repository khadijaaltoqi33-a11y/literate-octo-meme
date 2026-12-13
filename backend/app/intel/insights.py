"""Smart business insight cards (Phase 4, Step 6). Each answers one owner question from ledger figures computed
by code. They are read-only: price advice never changes a price (the owner approves it in the pricing calculator).
"""

from __future__ import annotations

from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import func, select

from app.finance import calc
from app.finance.calc import pct
from app.finance.deps import Ctx
from app.finance.reports import _shift_month, product_stats
from app.finance.transactions import today_muscat
from app.intel import service
from app.intel.series import build_history
from app.models import Category, Product, Recommendation, Transaction

D = Decimal
TARGET_MARGIN = D(30)
# practical, generic ideas per system expense category (shown as suggestions, never as computed figures)
TIPS = {
    "packaging": "packaging", "transport": "transport", "marketing": "marketing", "utilities": "utilities",
    "rent": "rent", "telecom": "telecom", "supplies": "supplies", "wages": "wages", "maintenance": "maintenance",
    "fees": "fees",
}


def _q(v: Decimal) -> str:
    return str(v.quantize(D("0.1"), ROUND_HALF_UP))


async def expense_by_category(ctx: Ctx, f: date, t: date) -> dict[str, dict]:
    rows = (await ctx.db.execute(
        select(Category.id, Category.key, Category.name_ar, Category.name_en, func.sum(Transaction.total_baisa))
        .select_from(Transaction).outerjoin(Category, Category.id == Transaction.category_id)
        .where(Transaction.business_id == ctx.business_id, Transaction.type == "expense",
               Transaction.status == "confirmed", Transaction.txn_date >= f, Transaction.txn_date <= t)
        .group_by(Category.id, Category.key, Category.name_ar, Category.name_en))).all()
    return {(k or (f"c:{i}" if i else "uncategorised")): {"name_ar": ar or "بدون تصنيف", "name_en": en or "Uncategorised",
                                                           "amount_baisa": int(v)} for i, k, ar, en, v in rows}


# ------------------------------------------------------------------------------------------- status
async def business_status(ctx: Ctx, dash: dict) -> dict:
    p, pp, pos = dash["pnl"], dash["previous_pnl"], dash["position"]
    hv = await service.health_overview(ctx, history_months=0)
    recs = (await ctx.db.execute(
        select(Recommendation).where(Recommendation.business_id == ctx.business_id,
                                     Recommendation.status.in_(("new", "seen")),
                                     Recommendation.kind.in_(("risk", "anomaly")))
        .order_by(func.array_position(["critical", "serious", "warning", "info"], Recommendation.severity),
                  Recommendation.created_at.desc()).limit(3))).scalars().all()
    return {"kind": "status", "period": dash["period"], "previous_period": dash["previous_period"],
            "revenue_baisa": int(p["total_revenue"]), "previous_revenue_baisa": int(pp["total_revenue"]),
            "expenses_baisa": int(p["cogs"]) + int(p["expenses"]),
            "previous_expenses_baisa": int(pp["cogs"]) + int(pp["expenses"]),
            "net_profit_baisa": int(p["net_profit"]), "previous_net_profit_baisa": int(pp["net_profit"]),
            "net_margin_pct": p.get("net_margin_pct"), "cash_balance_baisa": int(pos["cash_balance"]),
            "receivables_baisa": int(pos["receivables"]), "growth": dash["growth"],
            "transactions_count": dash["transactions_count"],
            "health": {"status": hv["status"], "score": hv["score"], "band": hv["band"], "reasons": hv["reasons"]},
            "alerts": [{"id": str(r.id), "code": r.code, "severity": r.severity, "title": r.text} for r in recs]}


# ------------------------------------------------------------------------------------------- profit drivers
async def profit_drivers(ctx: Ctx, dash: dict) -> dict:
    """Decomposes the change in net profit between the period and the comparable previous period:
    delta profit = delta revenue - delta COGS - sum(delta expense category). Exact identity, no estimate."""
    p, pp = dash["pnl"], dash["previous_pnl"]
    f, t = date.fromisoformat(dash["period"]["from"]), date.fromisoformat(dash["period"]["to"])
    pf, pt = date.fromisoformat(dash["previous_period"]["from"]), date.fromisoformat(dash["previous_period"]["to"])
    cur_c, prev_c = await expense_by_category(ctx, f, t), await expense_by_category(ctx, pf, pt)
    net, pnet = int(p["net_profit"]), int(pp["net_profit"])
    rev_d = int(p["total_revenue"]) - int(pp["total_revenue"])
    cogs_d = int(p["cogs"]) - int(pp["cogs"])
    drivers = [{"code": "revenue", "effect_baisa": rev_d, "current_baisa": int(p["total_revenue"]),
                "previous_baisa": int(pp["total_revenue"])},
               {"code": "cogs", "effect_baisa": -cogs_d, "current_baisa": int(p["cogs"]), "previous_baisa": int(pp["cogs"])}]
    for k in set(cur_c) | set(prev_c):
        c, q = cur_c.get(k, {}).get("amount_baisa", 0), prev_c.get(k, {}).get("amount_baisa", 0)
        meta = cur_c.get(k) or prev_c.get(k)
        if c != q:
            drivers.append({"code": "expense", "category_key": k, "name_ar": meta["name_ar"], "name_en": meta["name_en"],
                            "effect_baisa": -(c - q), "current_baisa": c, "previous_baisa": q})
    # owner-recorded expenses that are not categorised still count (difference vs total opex)
    other = -((int(p["expenses"]) - sum(x["amount_baisa"] for x in cur_c.values()))
              - (int(pp["expenses"]) - sum(x["amount_baisa"] for x in prev_c.values())))
    if other:
        drivers.append({"code": "other_expenses", "effect_baisa": other})
    # Largest effects first, whatever their sign (a rise must not hide its main driver behind small negatives).
    drivers.sort(key=lambda d: (-abs(d["effect_baisa"]), d["effect_baisa"]))
    stats_c = {s.product_id: s for s in await product_stats(ctx, f, t) if s.product_id}
    stats_p = {s.product_id: s for s in await product_stats(ctx, pf, pt) if s.product_id}
    prods = []
    for pid in set(stats_c) | set(stats_p):
        a, b = stats_c.get(pid), stats_p.get(pid)
        prods.append({"name": (a or b).name, "profit_baisa": a.profit_baisa if a else 0,  # type: ignore[union-attr]
                      "previous_profit_baisa": b.profit_baisa if b else 0,
                      "change_baisa": (a.profit_baisa if a else 0) - (b.profit_baisa if b else 0)})
    prods.sort(key=lambda x: x["change_baisa"])
    has_prev = int(pp["total_revenue"]) != 0 or int(pp["cogs"]) != 0 or int(pp["expenses"]) != 0
    change = net - pnet
    verdict = "no_previous" if not has_prev else "down" if change < 0 else "up" if change > 0 else "flat"
    gm, pgm = p.get("gross_margin_pct"), pp.get("gross_margin_pct")
    return {"kind": "profit_drivers", "period": dash["period"], "previous_period": dash["previous_period"],
            "verdict": verdict, "net_profit_baisa": net, "previous_net_profit_baisa": pnet, "change_baisa": change,
            "gross_margin_pct": gm, "previous_gross_margin_pct": pgm,
            "drivers": [d for d in drivers if d["effect_baisa"] != 0][:6],
            "products": [x for x in prods if x["change_baisa"] != 0][:3] if verdict == "down" else
            [x for x in reversed(prods) if x["change_baisa"] != 0][:3],
            "identity_check": change == sum(d["effect_baisa"] for d in drivers)}


# ------------------------------------------------------------------------------------------- expenses
async def expense_reduction(ctx: Ctx) -> dict:
    """Largest and fastest-rising expense lines over the last 3 complete months vs the 3 before. The 10% scenario is
    plain arithmetic on the recorded average, shown as a 'what if', not a promise."""
    h = await build_history(ctx)
    if h.n < 1:
        return {"kind": "expense_reduction", "status": "insufficient", "months_used": 0}
    cur, prev = h.months[-3:], h.months[-6:-3]
    keys = {k for m in cur + prev for k in m.categories}
    rows = []
    total = sum(m.opex for m in cur)
    for k in keys:
        c = sum(m.categories.get(k, 0) for m in cur)
        p = sum(m.categories.get(k, 0) for m in prev)
        ar, en = h.category_names.get(k, (k, k))
        rows.append({"category_key": k, "name_ar": ar, "name_en": en, "monthly_avg_baisa": c // len(cur),
                     "share_pct": str(pct(c, total)) if total else None,
                     "growth_pct": str(calc.growth_pct(c, p)) if len(prev) == 3 and p > 0 else None,
                     "tip": TIPS.get(k)})
    rows.sort(key=lambda r: -r["monthly_avg_baisa"])
    rising = sorted([r for r in rows if r["growth_pct"] is not None and D(r["growth_pct"]) >= 15],
                    key=lambda r: -D(r["growth_pct"]))[:3]
    top = rows[0] if rows else None
    rev = sum(m.revenue for m in cur)
    cogs = sum(m.cogs for m in cur)
    return {"kind": "expense_reduction", "status": "ok" if rows else "no_expenses", "months_used": len(cur),
            "months": [m.month for m in cur], "opex_monthly_avg_baisa": total // len(cur),
            "cogs_monthly_avg_baisa": cogs // len(cur),
            "opex_to_revenue_pct": str(pct(total, rev)) if rev else None, "categories": rows[:6], "rising": rising,
            "scenario": ({"category_key": top["category_key"], "name_ar": top["name_ar"], "name_en": top["name_en"],
                          "cut_pct": 10, "monthly_saving_baisa": top["monthly_avg_baisa"] // 10} if top else None)}


# ------------------------------------------------------------------------------------------- pricing
async def price_review(ctx: Ctx, product_id: str | None) -> dict:
    """For each active product (or the one asked about): price vs recorded unit cost, margin vs a 30% target, the
    price that reaches the target (calc.pricing), and the realised margin of the last 90 days of sales."""
    q = select(Product).where(Product.business_id == ctx.business_id, Product.archived_at.is_(None),
                              Product.kind == "product")
    if product_id:
        q = q.where(Product.id == product_id)
    prods = list((await ctx.db.execute(q.order_by(Product.name))).scalars())
    t = today_muscat()
    stats = {s.product_id: s for s in await product_stats(ctx, _shift_month(t, -3), t) if s.product_id}
    rows = []
    for p in prods:
        s = stats.get(p.id)
        row = {"product_id": str(p.id), "name": p.name, "price_baisa": p.price_baisa, "unit_cost_baisa": p.unit_cost_baisa,
               "sold_qty_90d": str(s.quantity_sold) if s else "0",
               "realised_margin_pct": str(s.margin_pct) if s and s.margin_pct is not None else None}
        if p.unit_cost_baisa <= 0:
            row["verdict"] = "no_cost"
        elif p.price_baisa <= 0:
            row["verdict"] = "no_price"
        else:
            margin = D(p.price_baisa - p.unit_cost_baisa) * 100 / D(p.price_baisa)
            res = calc.pricing(calc.PricingInput(raw_materials=p.unit_cost_baisa, quantity=D(1), margin_pct=TARGET_MARGIN))
            row.update(margin_pct=_q(margin), target_margin_pct=str(TARGET_MARGIN), target_price_baisa=res.suggested.price,
                       break_even_baisa=res.break_even_price,
                       verdict="below_cost" if p.price_baisa <= p.unit_cost_baisa else
                       "below_target" if margin < TARGET_MARGIN else "ok")
        rows.append(row)
    order = {"below_cost": 0, "below_target": 1, "no_cost": 2, "no_price": 3, "ok": 4}
    rows.sort(key=lambda r: (order[r["verdict"]], r["name"]))
    return {"kind": "price_review", "status": "ok" if rows else "no_products", "products": rows[:8],
            "target_margin_pct": str(TARGET_MARGIN), "single": bool(product_id),
            "pricing_link": f"/app/pricing?product={product_id}" if product_id else "/app/pricing",
            "never_auto_applied": True}


# ------------------------------------------------------------------------------------------- liquidity
async def liquidity(ctx: Ctx) -> dict:
    fc = await service.forecast_overview(ctx, 3)
    st = await service.get_settings(ctx)
    total, overdue = await service.overdue_receivables(ctx, today_muscat(), st.receivable_days)
    hist = fc["history"][-3:]
    avg_out = sum(m["cash_out_baisa"] for m in hist) // len(hist) if hist else 0
    cash = fc["cash_balance_baisa"]
    cover = _q(D(cash) / D(avg_out)) if avg_out > 0 and cash >= 0 else None
    c = fc["cash"]
    if c.get("status") == "insufficient":
        verdict = "risk" if cash < 0 else "insufficient_data"
    elif cash < 0 or c.get("shortfall") == "likely":
        verdict = "risk"
    elif c.get("shortfall") == "possible" or (cover is not None and D(cover) < 1) or \
            (st.low_cash_baisa and cash < st.low_cash_baisa):
        verdict = "watch"
    else:
        verdict = "ok"
    return {"kind": "liquidity", "verdict": verdict, "cash_balance_baisa": cash, "avg_monthly_cash_out_baisa": avg_out,
            "cover_months": cover, "receivables_baisa": total, "overdue_receivables_baisa": overdue,
            "overdue_days": st.receivable_days, "payables_baisa": fc["payables_baisa"],
            "months_used": fc["months_used"], "sufficiency": fc["sufficiency"],
            "shortfall": c.get("shortfall"), "shortfall_month": c.get("shortfall_month"),
            "funding_need_baisa": c.get("funding_need_baisa"),
            "funding_need_pessimistic_baisa": c.get("funding_need_pessimistic_baisa"),
            "path": c.get("path", []), "low_cash_threshold_baisa": st.low_cash_baisa}


async def cash_forecast_card(ctx: Ctx) -> dict:
    """The assistant's cash forecast now uses the same engine as the forecasting dashboard."""
    fc = await service.forecast_overview(ctx, 3)
    c = fc["cash"]
    if c.get("status") == "insufficient":
        return {"kind": "forecast", "status": "insufficient_data", "months_used": fc["months_used"],
                "min_months": fc["thresholds"]["min_months"], "cash_now_baisa": fc["cash_balance_baisa"]}
    ev_in, ev_out = fc["cash_in"]["evaluation"], fc["cash_out"]["evaluation"]
    nxt = c["path"][1] if len(c["path"]) > 1 else c["path"][0]
    return {"kind": "forecast", "status": "ok", "sufficiency": fc["sufficiency"], "months_used": fc["months_used"],
            "method_in": fc["cash_in"]["method"], "method_out": fc["cash_out"]["method"],
            "wape_in_pct": ev_in["wape_pct"] if ev_in else None, "wape_out_pct": ev_out["wape_pct"] if ev_out else None,
            "cash_now_baisa": fc["cash_balance_baisa"], "path": c["path"], "shortfall": c["shortfall"],
            "shortfall_month": c["shortfall_month"], "funding_need_baisa": c["funding_need_baisa"],
            "next_month": nxt["month"], "projected_cash_baisa": nxt["balance"], "low_baisa": nxt["pessimistic"],
            "high_baisa": nxt["optimistic"]}

