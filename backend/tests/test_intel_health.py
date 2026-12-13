"""Business health indicator: component formulas against hand-computed values, and no score without enough data."""

from datetime import date
from decimal import ROUND_HALF_UP
from decimal import Decimal as D

from app.intel import health as H
from app.intel.series import History, Month


def hist(rows: list[dict]) -> History:
    ms = []
    for i, r in enumerate(rows):
        m = Month(f"2026-{i + 1:02d}", revenue=r.get("rev", 0), cogs=r.get("cogs", 0), opex=r.get("opex", 0),
                  cash_in=r.get("cin", 0), cash_out=r.get("cout", 0), transactions=r.get("tx", 5),
                  product_sales=r.get("ps", 0), sales_without_cost=r.get("wc", 0))
        m.net_profit = m.revenue - m.cogs - m.opex
        ms.append(m)
    return History(ms, Month("2026-12"), date(2026, 12, 14), date(2026, 1, 1))


def test_lin_mapping_is_clamped_both_directions():
    assert H.lin(D(10), D(-10), D(25)) == D(20) / D(35) * 100
    assert H.lin(D(50), D(-10), D(25)) == 100 and H.lin(D(-50), D(-10), D(25)) == 0
    assert H.lin(D("0.15"), D("0.8"), D("0.15")) == 100       # decreasing scale


def test_profitability_reference():
    c = H.profitability(hist([{"rev": 1000, "opex": 900}] * 3))     # margin 10% -> (10+10)/35*100 = 57.1
    assert (c.score, c.inputs["net_margin_pct"]) == (57, "10.0")
    assert not H.profitability(hist([{"rev": 0, "opex": 10}] * 3)).available     # no revenue -> not computed


def test_revenue_stability_reference():
    assert H.revenue_stability(hist([{"rev": 1000}] * 4)).score == 100
    c = H.revenue_stability(hist([{"rev": 500}, {"rev": 1000}, {"rev": 1500}]))
    # pstdev = 408.25, cv = 0.41 -> (0.408 - 0.8) / (0.15 - 0.8) * 100 = 60.3
    assert (c.score, c.inputs["cv"]) == (60, "0.41")
    assert not H.revenue_stability(hist([{"rev": 500}] * 2)).available


def test_expense_control_reference():
    rows = [{"rev": 1000, "opex": 300}] * 3 + [{"rev": 1000, "opex": 345}] * 3   # expenses +15%, revenue 0%
    c = H.expense_control(hist(rows))
    assert (c.score, c.inputs["gap_pct_points"]) == (50, "15.0")                 # 15 of 30 points
    assert H.expense_control(hist([{"rev": 1000, "opex": 300}] * 3 + [{"rev": 1300, "opex": 330}] * 3)).score == 100
    assert not H.expense_control(hist([{"rev": 1000, "opex": 300}] * 3)).available   # needs 4 months


def test_cash_flow_reference():
    rows = [{"cin": 1000, "cout": 1000}] * 3
    c = H.cash_flow(hist(rows), 1000)
    # cover = 1000 / 1000 = 1 month -> 50; all months non-negative -> 100; 0.6*50 + 0.4*100 = 70
    assert (c.score, c.inputs["cover_months"]) == (70, "1.0")
    assert H.cash_flow(hist(rows), -5).score == 0
    assert not H.cash_flow(hist([{"cin": 0, "cout": 0}] * 3), 100).available


def test_collection_reference():
    h = hist([{"rev": 1000}] * 3)
    assert H.collection(h, 0, None).score == 100
    # receivables 900 = 30% of 3000 -> (30 - 60) / (10 - 60) * 100 = 60; half of it older than 60 days -> 50
    c = H.collection(h, 900, 450)
    assert c.score == 56            # 0.6 * 60 + 0.4 * 50


def test_record_completeness_reference():
    rows = [{"tx": 5, "ps": 1000, "wc": 0}] * 3 + [{"tx": 0}] * 3
    c = H.record_completeness(hist(rows))
    # 3 of 6 months active -> 50; cost recorded on 100% of the last 3 months' product sales (none) -> 100
    assert c.score == 75


def test_overall_score_is_the_weighted_mean_of_available_components():
    rows = [{"rev": 1000, "opex": 800, "cin": 1000, "cout": 800, "tx": 5}] * 6
    r = H.health(hist(rows), cash_balance=800, receivables=0, overdue_61_plus=None, transactions_total=30)
    assert r["status"] == "ok" and r["disclaimer"] == "internal_indicator_not_credit_score"
    avail = [c for c in r["components"] if c["available"]]
    mean = sum(D(c["score"]) * c["weight"] for c in avail) / sum(c["weight"] for c in avail)
    expected = int(mean.quantize(D(1), rounding=ROUND_HALF_UP))      # half-up, like every figure in Dafter
    assert r["score"] == expected and 0 <= r["score"] <= 100
    assert set(r["strengths"]) == {c["code"] for c in avail if c["score"] >= 75}
    assert sum(H.WEIGHTS.values()) == 100


def test_no_score_when_data_is_insufficient():
    few_months = H.health(hist([{"rev": 1000, "opex": 500, "cin": 1000, "cout": 500}] * 2), 500, 0, None, 30)
    assert few_months["status"] == "insufficient" and few_months["score"] is None
    assert "need_3_complete_months" in few_months["reasons"]
    few_txns = H.health(hist([{"rev": 1000, "opex": 500, "cin": 1000, "cout": 500}] * 6), 500, 0, None, 4)
    assert few_txns["score"] is None and "need_10_transactions" in few_txns["reasons"]
    no_rev = H.health(hist([{"opex": 500, "cout": 500}] * 6), 500, 0, None, 30)
    assert no_rev["score"] is None and "missing_profitability" in no_rev["reasons"]
    assert any(c["available"] for c in no_rev["components"])      # what can be computed is still shown
