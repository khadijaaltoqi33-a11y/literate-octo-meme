"""Business health indicator (0-100) — explainable, deterministic, and only computed when there is enough data.

This is an INTERNAL business-support indicator for the owner. It is not a credit score and not a financing
eligibility decision.

Each component maps one documented measure linearly onto 0-100 (`lin`, clamped) from the last complete months:

| component            | weight | measure (last complete months)                                         | 0 at   | 100 at |
|----------------------|--------|------------------------------------------------------------------------|--------|--------|
| profitability        | 25     | net margin % over last <=3 months                                       | -10%   | 25%  |
| revenue_stability    | 15     | coefficient of variation of monthly revenue, last <=6 months (>=3)       | 0.80   | 0.15 |
| expense_control      | 15     | expense growth minus revenue growth (pct points), last k vs previous k  | +30    | <=0  |
|                      |        | months, k = min(3, n // 2) >= 2                                          |        |      |
| cash_flow            | 20     | 60%: cash cover = cash / avg monthly cash out (last <=3 months)          | 0      | 2 mo.|
|                      |        | 40%: share of last <=6 months with non-negative net cash flow            | 0%     | 100% |
| collection           | 15     | 60%: open receivables / revenue of last <=3 months                      | 60%    | 10%  |
|                      |        | 40%: share of receivables NOT older than 60 days (when ages are known)   | 0%     | 100% |
| record_completeness  | 10     | 50%: share of the last <=6 months with records; 50%: share of product   |        |      |
|                      |        | sales recorded with a unit cost (last <=3 months)                        |        |      |

Overall = weighted mean of the AVAILABLE components (weights renormalised), reported only when there are at
least 3 complete months of history, at least 10 confirmed transactions, and at least 4 of 6 components including
profitability and cash_flow. Otherwise the status is `insufficient` with the reasons; components that can be
computed are still shown.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

from app.intel.series import History

D = Decimal
WEIGHTS = {"profitability": 25, "revenue_stability": 15, "expense_control": 15, "cash_flow": 20,
           "collection": 15, "record_completeness": 10}
MIN_MONTHS = 3
MIN_TRANSACTIONS = 10
MIN_COMPONENTS = 4
REQUIRED = ("profitability", "cash_flow")


def lin(x: Decimal, zero_at: Decimal, hundred_at: Decimal) -> Decimal:
    """Linear map of x onto 0..100 with clamping. Works for both increasing and decreasing scales."""
    if hundred_at == zero_at:
        raise ValueError("degenerate scale")
    v = (x - zero_at) / (hundred_at - zero_at) * 100
    return min(D(100), max(D(0), v))


def q1(v: Decimal) -> str:
    return str(v.quantize(D("0.1"), ROUND_HALF_UP))


def score_int(v: Decimal) -> int:
    return int(v.quantize(D(1), ROUND_HALF_UP))


@dataclass
class Component:
    code: str
    available: bool
    score: int | None = None
    inputs: dict | None = None
    reason: str | None = None

    def as_dict(self) -> dict:
        return {"code": self.code, "weight": WEIGHTS[self.code], "available": self.available, "score": self.score,
                "inputs": self.inputs or {}, "reason": self.reason}


def _active(h: History) -> list:
    return [m for m in h.months if m.transactions or m.revenue or m.expenses or m.cash_in or m.cash_out]


def profitability(h: History) -> Component:
    last = h.months[-3:]
    rev = sum(m.revenue for m in last)
    if not last or rev <= 0:
        return Component("profitability", False, reason="no_revenue")
    net = sum(m.net_profit for m in last)
    margin = D(net) * 100 / D(rev)
    return Component("profitability", True, score_int(lin(margin, D(-10), D(25))),
                     {"months": len(last), "revenue_baisa": rev, "net_profit_baisa": net, "net_margin_pct": q1(margin)})


def revenue_stability(h: History) -> Component:
    last = h.months[-6:]
    if len(last) < 3:
        return Component("revenue_stability", False, reason="need_3_months")
    vals = [D(m.revenue) for m in last]
    mean = sum(vals, D(0)) / len(vals)
    if mean <= 0:
        return Component("revenue_stability", False, reason="no_revenue")
    var = sum(((v - mean) ** 2 for v in vals), D(0)) / len(vals)
    cv = var.sqrt() / mean
    return Component("revenue_stability", True, score_int(lin(cv, D("0.8"), D("0.15"))),
                     {"months": len(last), "mean_revenue_baisa": int(mean.quantize(D(1), ROUND_HALF_UP)),
                      "cv": str(cv.quantize(D("0.01"), ROUND_HALF_UP))})


def expense_control(h: History) -> Component:
    k = min(3, h.n // 2)
    if k < 2:
        return Component("expense_control", False, reason="need_4_months")
    cur, prev = h.months[-k:], h.months[-2 * k:-k]
    ce, pe = sum(m.expenses for m in cur), sum(m.expenses for m in prev)
    cr, pr = sum(m.revenue for m in cur), sum(m.revenue for m in prev)
    if pe <= 0 or pr <= 0:
        return Component("expense_control", False, reason="no_previous_base")
    ge, gr = D(ce - pe) * 100 / D(pe), D(cr - pr) * 100 / D(pr)
    diff = ge - gr
    return Component("expense_control", True, score_int(lin(diff, D(30), D(0))),
                     {"months_each": k, "expenses_growth_pct": q1(ge), "revenue_growth_pct": q1(gr),
                      "gap_pct_points": q1(diff), "expenses_baisa": ce, "previous_expenses_baisa": pe})


def cash_flow(h: History, cash_balance: int) -> Component:
    moving = [m for m in h.months if m.cash_in or m.cash_out]
    if len(moving) < 2:
        return Component("cash_flow", False, reason="need_2_months_cash")
    last3 = h.months[-3:]
    avg_out = D(sum(m.cash_out for m in last3)) / len(last3)
    last6 = h.months[-6:]
    pos_share = D(sum(1 for m in last6 if m.net_cash >= 0)) / len(last6)
    if cash_balance < 0:
        return Component("cash_flow", True, 0, {"cash_balance_baisa": cash_balance, "cover_months": None,
                                                "positive_months_pct": q1(pos_share * 100)})
    cover = D(cash_balance) / avg_out if avg_out > 0 else D(2)
    s = D("0.6") * lin(cover, D(0), D(2)) + D("0.4") * pos_share * 100
    return Component("cash_flow", True, score_int(s),
                     {"cash_balance_baisa": cash_balance, "avg_monthly_cash_out_baisa": int(avg_out.quantize(D(1))),
                      "cover_months": str(cover.quantize(D("0.1"), ROUND_HALF_UP)),
                      "positive_months_pct": q1(pos_share * 100), "months": len(last6)})


def collection(h: History, receivables: int, overdue_61_plus: int | None) -> Component:
    rev = sum(m.revenue for m in h.months[-3:])
    if rev <= 0:
        return Component("collection", False, reason="no_revenue")
    ratio = D(max(receivables, 0)) * 100 / D(rev)
    part1 = lin(ratio, D(60), D(10))
    inputs = {"receivables_baisa": receivables, "receivables_to_revenue_pct": q1(ratio)}
    if overdue_61_plus is None or receivables <= 0:
        s = part1
    else:
        fresh = D(100) - D(overdue_61_plus) * 100 / D(receivables)
        s = D("0.6") * part1 + D("0.4") * fresh
        inputs.update(overdue_61_plus_baisa=overdue_61_plus, not_overdue_pct=q1(fresh))
    return Component("collection", True, score_int(s), inputs)


def record_completeness(h: History) -> Component:
    last6 = h.months[-6:]
    if not last6:
        return Component("record_completeness", False, reason="no_history")
    active = D(sum(1 for m in last6 if m.transactions)) / len(last6)
    ps = sum(m.product_sales for m in h.months[-3:])
    wc = sum(m.sales_without_cost for m in h.months[-3:])
    with_cost = D(100) - (D(wc) * 100 / D(ps) if ps else D(0))
    s = D("0.5") * active * 100 + D("0.5") * with_cost
    return Component("record_completeness", True, score_int(s),
                     {"active_months": int(active * len(last6)), "months": len(last6),
                      "sales_with_cost_pct": q1(with_cost)})


def health(h: History, cash_balance: int, receivables: int, overdue_61_plus: int | None, transactions_total: int) -> dict:
    comps = [profitability(h), revenue_stability(h), expense_control(h), cash_flow(h, cash_balance),
             collection(h, receivables, overdue_61_plus), record_completeness(h)]
    avail = [c for c in comps if c.available]
    reasons = []
    if h.n < MIN_MONTHS:
        reasons.append("need_3_complete_months")
    if transactions_total < MIN_TRANSACTIONS:
        reasons.append("need_10_transactions")
    if len(avail) < MIN_COMPONENTS:
        reasons.append("need_4_components")
    for code in REQUIRED:
        if not any(c.code == code for c in avail):
            reasons.append(f"missing_{code}")
    out = {"status": "insufficient" if reasons else "ok", "reasons": reasons,
           "components": [c.as_dict() for c in comps], "months_used": h.n,
           "as_of_month": h.months[-1].month if h.months else None,
           "disclaimer": "internal_indicator_not_credit_score"}
    if reasons:
        out.update(score=None, band=None, strengths=[], risks=[], improvements=[])
        return out
    wsum = sum(WEIGHTS[c.code] for c in avail)
    total = sum(D(c.score) * WEIGHTS[c.code] for c in avail) / wsum  # type: ignore[arg-type]
    score = score_int(total)
    out.update(score=score, band="strong" if score >= 75 else "fair" if score >= 50 else "attention",
               strengths=[c.code for c in avail if c.score >= 75],  # type: ignore[operator]
               risks=[c.code for c in avail if c.score <= 45],  # type: ignore[operator]
               improvements=[c.code for c in sorted(avail, key=lambda c: c.score) if c.score < 75][:3])  # type: ignore
    return out
