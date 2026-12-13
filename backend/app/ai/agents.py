"""Specialised analysis "agents" (Financial Analysis, Cash-flow Forecasting, Risk Detection, Business Opportunity,
Financing Readiness). They are deterministic functions over numbers that the reporting service already computed
from the ledger: no LLM is involved in any figure. Each returns a structured card (dict) the UI renders.

Thresholds are simple, documented heuristics for very small businesses, not credit or investment advice.
"""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal

from app.finance.calc import pct

D = Decimal


def _i(v) -> int:
    return int(v or 0)


# ------------------------------------------------------------------------------------------- analysis
def summary_card(dash: dict) -> dict:
    p, pos = dash["pnl"], dash["position"]
    return {
        "kind": "summary", "period": dash["period"],
        "gross_sales_baisa": _i(p["gross_sales"]), "revenue_baisa": _i(p["total_revenue"]),
        "expenses_baisa": _i(p["cogs"]) + _i(p["expenses"]), "net_profit_baisa": _i(p["net_profit"]),
        "net_margin_pct": p.get("net_margin_pct"), "cash_balance_baisa": _i(pos["cash_balance"]),
        "receivables_baisa": _i(pos["receivables"]), "payables_baisa": _i(pos["payables"]),
        "transactions_count": dash["transactions_count"], "growth": dash["growth"],
    }


def trends_card(dash: dict, months: int = 6) -> dict:
    series = [m for m in dash["monthly"]][-months:]
    active = [m for m in series if m["revenue_baisa"] or m["expenses_baisa"]]
    direction = None
    if len(active) >= 2:
        a, b = active[-2]["revenue_baisa"], active[-1]["revenue_baisa"]
        direction = "up" if b > a else "down" if b < a else "flat"
    best = max(series, key=lambda m: m["revenue_baisa"]) if active else None
    return {"kind": "trends", "series": series, "direction": direction,
            "best_month": best["month"] if best else None, "months_with_data": len(active)}


# ------------------------------------------------------------------------------------------- forecast
def forecast_card(dash: dict) -> dict:
    """Next-month cash projection = average monthly net cash flow of the last 3 *complete* months with
    activity, applied to today's cash balance. A simple average, clearly labelled as an estimate."""
    months = dash["monthly"][:-1]  # exclude the current (incomplete) month
    active = [m for m in months if m["cash_in_baisa"] or m["cash_out_baisa"]][-3:]
    cash_now = _i(dash["position"]["cash_balance"])
    if len(active) < 2:
        return {"kind": "forecast", "status": "insufficient_data", "months_used": len(active),
                "cash_now_baisa": cash_now}
    n = len(active)
    avg_in = sum(m["cash_in_baisa"] for m in active) // n
    avg_out = sum(m["cash_out_baisa"] for m in active) // n
    net = avg_in - avg_out
    nets = [m["cash_in_baisa"] - m["cash_out_baisa"] for m in active]
    spread = max(nets) - min(nets)
    projected = cash_now + net
    return {"kind": "forecast", "status": "ok", "method": "average_last_complete_months", "months_used": n,
            "months": [m["month"] for m in active], "avg_cash_in_baisa": avg_in, "avg_cash_out_baisa": avg_out,
            "avg_net_baisa": net, "cash_now_baisa": cash_now, "projected_cash_baisa": projected,
            "low_baisa": projected - spread // 2, "high_baisa": projected + spread // 2,
            "runway_months": (str((D(cash_now) / D(-net)).quantize(D("0.1"), ROUND_HALF_UP))
                              if net < 0 and cash_now > 0 else None)}


# ------------------------------------------------------------------------------------------- risks
def risks_card(dash: dict) -> dict:
    p, pos = dash["pnl"], dash["position"]
    revenue, net = _i(p["total_revenue"]), _i(p["net_profit"])
    out: list[dict] = []

    def add(code: str, severity: str, **vals) -> None:
        out.append({"code": code, "severity": severity, **vals})

    if dash["transactions_count"] == 0:
        add("no_records", "warning")
    if revenue > 0 and net < 0:
        add("loss", "critical", net_profit_baisa=net)
    margin = pct(net, revenue) if revenue else None
    if margin is not None and D(0) <= margin < D(10):
        add("thin_margin", "warning", margin_pct=str(margin))
    recv = _i(pos["receivables"])
    if revenue > 0 and recv * 100 > revenue * 30:
        add("high_receivables", "serious", receivables_baisa=recv, share_pct=str(pct(recv, revenue)))
    old = sum(b["amount_baisa"] for b in dash["receivables_aging"] if b["bucket"] in ("61-90", "90+"))
    if old > 0:
        add("old_receivables", "serious", amount_baisa=old)
    debtors = dash["top_debtors"]
    if recv > 0 and debtors and debtors[0]["amount_baisa"] * 2 > recv and len(debtors) > 1:
        add("debtor_concentration", "warning", name=debtors[0]["name"], amount_baisa=debtors[0]["amount_baisa"])
    cash = _i(pos["cash_balance"])
    if cash < 0:
        add("negative_cash", "critical", cash_balance_baisa=cash)
    months = [m for m in dash["monthly"][:-1] if m["cash_out_baisa"]][-3:]
    if months and cash >= 0:
        avg_out = sum(m["cash_out_baisa"] for m in months) // len(months)
        if avg_out > 0 and cash < avg_out // 2:
            add("low_cash", "serious", cash_balance_baisa=cash, avg_monthly_out_baisa=avg_out)
    g = dash["growth"]
    if g.get("expenses_pct") and g.get("revenue_pct") and D(g["expenses_pct"]) > D(g["revenue_pct"]) + D(10):
        add("costs_rising_faster", "warning", expenses_pct=g["expenses_pct"], revenue_pct=g["revenue_pct"])
    dq = dash["data_quality"]
    if dq.get("sales_without_cost_pct") and D(dq["sales_without_cost_pct"]) >= D(20):
        add("missing_costs", "warning", share_pct=dq["sales_without_cost_pct"])
    if _i(pos["payables"]) > 0 and cash < _i(pos["payables"]):
        add("payables_exceed_cash", "serious", payables_baisa=_i(pos["payables"]), cash_balance_baisa=cash)
    order = {"critical": 0, "serious": 1, "warning": 2}
    out.sort(key=lambda r: order[r["severity"]])
    return {"kind": "risks", "items": out, "period": dash["period"]}


# ------------------------------------------------------------------------------------------- opportunities
def opportunities_card(dash: dict, products: list[dict]) -> dict:
    out: list[dict] = []
    prof = [s for s in dash["most_profitable"] if s["profit_baisa"] > 0]
    if prof:
        top = prof[0]
        out.append({"code": "push_top_product", "name": top["name"], "profit_baisa": top["profit_baisa"],
                    "margin_pct": str(top["margin_pct"]) if top["margin_pct"] is not None else None})
    for s in dash["best_selling"]:
        m = s["margin_pct"]
        if m is not None and D(str(m)) < D(15) and s["revenue_baisa"] > 0:
            out.append({"code": "low_margin_bestseller", "name": s["name"], "margin_pct": str(m)})
            break
    for p in products:
        if p["price_baisa"] > 0 and p["unit_cost_baisa"] > 0 and p["unit_cost_baisa"] >= p["price_baisa"]:
            out.append({"code": "price_below_cost", "name": p["name"], "price_baisa": p["price_baisa"],
                        "unit_cost_baisa": p["unit_cost_baisa"]})
    recv = _i(dash["position"]["receivables"])
    if recv > 0:
        out.append({"code": "collect_receivables", "amount_baisa": recv,
                    "names": [d["name"] for d in dash["top_debtors"][:3]]})
    if dash["expense_categories"]:
        top = dash["expense_categories"][0]
        if top["share_pct"] not in (None, "None") and D(top["share_pct"]) >= D(40):
            out.append({"code": "review_top_expense", "name_ar": top["name_ar"], "name_en": top["name_en"],
                        "share_pct": top["share_pct"]})
    no_cost = [p["name"] for p in products if p["kind"] == "product" and p["unit_cost_baisa"] == 0][:3]
    if no_cost:
        out.append({"code": "add_costs", "names": no_cost})
    return {"kind": "opportunities", "items": out}


# ------------------------------------------------------------------------------------------- financing
def financing_card(dash: dict, months_with_records: int) -> dict:
    """Preliminary readiness indicator (0-100) from record keeping and basic health. It is NOT a credit
    decision and does not predict any lender's answer."""
    p, pos = dash["pnl"], dash["position"]
    revenue, net = _i(p["total_revenue"]), _i(p["net_profit"])
    factors = []

    def f(code: str, score: int, weight: int, **vals) -> None:
        factors.append({"code": code, "score": score, "weight": weight, **vals})

    f("record_history", min(100, months_with_records * 100 // 6), 30, months=months_with_records)
    f("profitability", 100 if net > 0 else 40 if net == 0 else 0, 25, net_profit_baisa=net)
    recv_ratio = pct(_i(pos["receivables"]), revenue) if revenue else None
    f("receivables_control", 100 if recv_ratio is None or recv_ratio <= 20 else 60 if recv_ratio <= 40 else 20, 15,
      share_pct=str(recv_ratio) if recv_ratio is not None else None)
    cash = _i(pos["cash_balance"])
    f("cash_position", 100 if cash > 0 and cash >= _i(pos["payables"]) else 50 if cash > 0 else 0, 15,
      cash_balance_baisa=cash)
    dq = dash["data_quality"].get("sales_without_cost_pct")
    f("cost_records", 100 if dq in (None, "None") or D(dq) < 10 else 50 if D(dq) < 40 else 10, 15)
    score = sum(x["score"] * x["weight"] for x in factors) // sum(x["weight"] for x in factors)
    level = "good" if score >= 75 else "fair" if score >= 50 else "early"
    return {"kind": "financing", "score": score, "level": level, "factors": factors, "preliminary": True}
