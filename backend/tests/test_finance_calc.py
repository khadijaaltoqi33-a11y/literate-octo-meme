"""Pure calculation engine: precision, rounding, P&L identities, posting balance, pricing."""

from decimal import Decimal

import pytest

from app.core.money import MoneyError
from app.finance import calc, posting
from app.finance.calc import Balances, PricingInput


def test_parse_qty_precision_and_rejections():
    assert calc.parse_qty("1.5") == Decimal("1.500")
    assert calc.parse_qty("٢٫٢٥") == Decimal("2.250")
    for bad in ("0", "-1", "1.0001", "abc", "1000001"):
        with pytest.raises(MoneyError):
            calc.parse_qty(bad)
    with pytest.raises(MoneyError):
        calc.parse_qty(1.5)  # type: ignore[arg-type]


def test_line_total_half_up_to_baisa():
    assert calc.line_total(333, Decimal("3")) == 999
    assert calc.line_total(333, Decimal("1.5")) == 500       # 499.5 -> 500 (half up)
    assert calc.line_total(4500, Decimal("4")) == 18000
    assert calc.line_total(1, Decimal("0.499")) == 0
    assert calc.line_total(1, Decimal("0.500")) == 1


def test_no_float_drift_on_many_small_amounts():
    # 0.1 OMR added 1000 times must be exactly 100.000 OMR (floats give 99.9999...)
    assert sum([100] * 1000) == 100_000
    assert calc.line_total(100, Decimal("1000")) == 100_000


def test_pct_and_growth():
    assert calc.pct(850, 39500) == Decimal("2.2")
    assert calc.pct(1, 3) == Decimal("33.3")
    assert calc.pct(2, 3) == Decimal("66.7")
    assert calc.pct(5, 0) is None
    assert calc.growth_pct(1200, 1000) == Decimal("20.0")
    assert calc.growth_pct(800, 1000) == Decimal("-20.0")
    assert calc.growth_pct(100, 0) is None


@pytest.mark.parametrize("total,weights", [(1000, [1, 1, 1]), (1, [5, 5]), (999, [3333, 3333, 3334]),
                                           (0, [1, 2]), (7, [0, 0, 1]), (12345, [17000, 24000, 1])])
def test_allocate_proportional_sums_exactly(total, weights):
    parts = calc.allocate_proportional(total, weights)
    assert sum(parts) == total
    assert all(p >= 0 for p in parts)


def test_profit_and_loss_identities():
    b = Balances({"sales": -42000, "sales_discounts": 1000, "sales_returns": 4500, "other_income": -3000,
                  "cogs": 15900, "opex": 22750})
    p = calc.profit_and_loss(b)
    assert (p.gross_sales, p.net_sales, p.total_revenue) == (42000, 36500, 39500)
    assert p.gross_profit == 36500 - 15900 == 20600
    assert p.net_profit == 39500 - 15900 - 22750 == 850
    assert p.net_margin_pct == Decimal("2.2")
    assert p.gross_margin_pct == Decimal("56.4")


@pytest.mark.parametrize("kind", ["sale", "purchase", "expense", "other_income", "sale_return", "purchase_return"])
@pytest.mark.parametrize("paid", [0, 4000, 10000])
def test_every_posting_balances(kind, paid):
    discount = 500 if kind in ("sale", "purchase", "expense", "other_income") else 0
    lines = posting.build_lines(type=kind, subtotal=10500, discount=discount, paid=min(paid, 10500 - discount),
                                method="cash" if paid else "credit", cost=3000)
    assert sum(ln.debit for ln in lines) == sum(ln.credit for ln in lines) > 0
    rev = posting.reverse(lines)
    assert sum(ln.debit for ln in rev) == sum(ln.credit for ln in rev)


def test_sale_posting_separates_cash_receivable_and_revenue():
    lines = posting.build_lines(type="sale", subtotal=24000, discount=0, paid=10000, method="cash", cost=10500)
    by = {(ln.subtype, "dr" if ln.debit else "cr"): ln.debit or ln.credit for ln in lines}
    assert by == {("cash", "dr"): 10000, ("receivable", "dr"): 14000, ("sales", "cr"): 24000,
                  ("cogs", "dr"): 10500, ("inventory", "cr"): 10500}


def test_payment_types_must_be_fully_paid():
    for t in ("customer_payment", "supplier_payment", "owner_contribution", "owner_withdrawal"):
        with pytest.raises(posting.PostingError):
            posting.build_lines(type=t, subtotal=1000, discount=0, paid=500, method="cash")
    with pytest.raises(posting.PostingError):
        posting.build_lines(type="transfer", subtotal=1000, discount=0, paid=1000, method="cash", transfer_to="cash")


def test_pricing_reference_example():
    """20 boxes; raw 12, packaging 4, labour 6, other 2 OMR -> total 24.000, 1.200 per box."""
    r = calc.pricing(PricingInput(raw_materials=12000, packaging=4000, labor=6000, overhead=2000,
                                  quantity=Decimal(20), margin_pct=Decimal(30)))
    assert r.total_cost == 24000
    assert r.cost_per_unit == 1200
    assert r.break_even_price == 1200
    assert r.suggested.price == 1715                  # 1.200 / 0.70 = 1.71428 -> ceil 1.715
    assert r.suggested.profit_per_unit == 515
    assert r.suggested.total_profit == 1715 * 20 - 24000 == 10300
    assert r.suggested.margin_pct == Decimal("30.0")
    # fixed = labour 6 + other 2 = 8 OMR; variable/unit = 16/20 = 0.800; at 1.715 -> 8000/915 = 8.74 -> 9 units
    assert r.suggested.break_even_qty == 9
    assert [str(m) for m, _ in r.scenarios] == ["10", "20", "30", "40", "50"]


def test_pricing_simulation_and_edge_cases():
    base = dict(raw_materials=12000, packaging=4000, labor=6000, overhead=2000, quantity=Decimal(20))
    sim = calc.pricing(PricingInput(**base, price=1000)).simulated
    assert sim is not None and sim.total_profit == -4000 and sim.profit_per_unit == -200
    sim = calc.pricing(PricingInput(**base, price=700)).simulated
    assert sim is not None and sim.break_even_qty is None and sim.break_even_reason == "price_below_variable_cost"
    r = calc.pricing(PricingInput(raw_materials=1000, quantity=Decimal(3), margin_pct=Decimal(0)))
    assert r.cost_per_unit == 333 and r.break_even_price == 334   # ceiling: 3 x 0.334 >= 1.000
    assert r.suggested.break_even_reason == "no_fixed_costs"
    r = calc.pricing(PricingInput(raw_materials=1000, quantity=Decimal(1), margin_pct=Decimal(20), rounding_step=50))
    assert r.suggested.price == 1250
    with pytest.raises(MoneyError):
        calc.pricing(PricingInput(raw_materials=1000, margin_pct=Decimal(95)))
