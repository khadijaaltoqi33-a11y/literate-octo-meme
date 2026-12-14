"""Deterministic financial calculation engine.

Rules:
* Inputs and outputs are integer baisa (1 OMR = 1000 baisa). Ratios use Decimal. No floats, ever.
* Rounding is explicit: ROUND_HALF_UP to the baisa unless stated otherwise (break-even uses ceiling so that
  the resulting price never under-recovers cost).
* These functions are pure (no I/O) so they can be unit-tested exhaustively; the AI agent (Phase 3) may only
  *call* them through tools, never compute figures itself.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import ROUND_CEILING, ROUND_HALF_UP, Decimal, InvalidOperation

from app.core.money import PLAIN_DECIMAL, MoneyError

ZERO = Decimal(0)
HUNDRED = Decimal(100)
MAX_QTY = Decimal("1000000")


# --------------------------------------------------------------------------------------------- basics
def parse_qty(value: str | int | Decimal) -> Decimal:
    """Quantity with at most 3 decimal places, 0 < q <= 1,000,000. Accepts Arabic digits."""
    if isinstance(value, bool) or isinstance(value, float):
        raise MoneyError("float quantities are not accepted")
    if isinstance(value, str):
        s = value.strip().translate(str.maketrans("٠١٢٣٤٥٦٧٨٩٫", "0123456789."))
        if not PLAIN_DECIMAL.fullmatch(s) or "," in s or not any(ch.isdigit() for ch in s):
            raise MoneyError(f"invalid quantity: {value!r}")
        try:
            q = Decimal(s)
        except InvalidOperation as e:
            raise MoneyError(f"invalid quantity: {value!r}") from e
    else:
        q = Decimal(value)
    if not q.is_finite() or q <= 0 or q > MAX_QTY:
        raise MoneyError("quantity must be > 0 and <= 1,000,000")
    if q != q.quantize(Decimal("0.001")):
        raise MoneyError("quantity supports at most 3 decimal places")
    return q.quantize(Decimal("0.001"))


def round_baisa(value: Decimal) -> int:
    return int(value.quantize(Decimal(1), rounding=ROUND_HALF_UP))


def ceil_baisa(value: Decimal) -> int:
    return int(value.quantize(Decimal(1), rounding=ROUND_CEILING))


def line_total(unit_price_baisa: int, quantity: Decimal) -> int:
    """unit price x quantity, half-up to the baisa."""
    return round_baisa(Decimal(unit_price_baisa) * quantity)


def pct(numerator: int, denominator: int) -> Decimal | None:
    """numerator / denominator as a percentage with 1 decimal (half-up). None when the denominator is 0."""
    if denominator == 0:
        return None
    return (Decimal(numerator) * HUNDRED / Decimal(denominator)).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)


def growth_pct(current: int, previous: int) -> Decimal | None:
    """Period-over-period growth. Undefined (None) when the previous period is zero or negative."""
    if previous <= 0:
        return None
    return pct(current - previous, previous)


def allocate_proportional(total: int, weights: list[int]) -> list[int]:
    """Split `total` baisa across `weights` proportionally; the parts always sum exactly to `total`
    (largest-remainder method, ties broken by position)."""
    if total < 0 or any(w < 0 for w in weights):
        raise ValueError("negative values are not allowed")
    wsum = sum(weights)
    if wsum == 0:
        return [0] * len(weights)
    floors = [total * w // wsum for w in weights]
    remainders = [(total * w % wsum, -i) for i, w in enumerate(weights)]
    short = total - sum(floors)
    for _, neg_i in sorted(remainders, reverse=True)[:short]:
        floors[-neg_i] += 1
    return floors


# --------------------------------------------------------------------------------------------- statements
@dataclass(frozen=True)
class Balances:
    """Net movements per account subtype for a period: debit - credit (positive = debit balance)."""
    net: dict[str, int] = field(default_factory=dict)

    def dr(self, subtype: str) -> int:
        return self.net.get(subtype, 0)

    def cr(self, subtype: str) -> int:
        return -self.net.get(subtype, 0)


@dataclass(frozen=True)
class ProfitAndLoss:
    gross_sales: int        # sales before discounts and returns (what the user calls "total sales")
    discounts: int
    returns: int
    net_sales: int
    other_income: int
    total_revenue: int      # net sales + other income (accrual: includes unpaid credit sales)
    cogs: int
    gross_profit: int       # net sales - COGS
    expenses: int
    net_profit: int         # total revenue - COGS - expenses
    gross_margin_pct: Decimal | None
    net_margin_pct: Decimal | None


def profit_and_loss(period: Balances) -> ProfitAndLoss:
    gross_sales = period.cr("sales")
    discounts = period.dr("sales_discounts")
    returns = period.dr("sales_returns")
    net_sales = gross_sales - discounts - returns
    other_income = period.cr("other_income")
    total_revenue = net_sales + other_income
    cogs = period.dr("cogs")
    expenses = period.dr("opex")
    gross_profit = net_sales - cogs
    net_profit = total_revenue - cogs - expenses
    return ProfitAndLoss(
        gross_sales=gross_sales, discounts=discounts, returns=returns, net_sales=net_sales,
        other_income=other_income, total_revenue=total_revenue, cogs=cogs, gross_profit=gross_profit,
        expenses=expenses, net_profit=net_profit, gross_margin_pct=pct(gross_profit, net_sales),
        net_margin_pct=pct(net_profit, total_revenue))


@dataclass(frozen=True)
class Position:
    """Balances at a point in time (cumulative since the first record)."""
    cash: int
    bank: int
    cash_balance: int        # cash + bank
    receivables: int         # customers owe the business
    payables: int            # the business owes suppliers
    inventory: int


def position(cumulative: Balances) -> Position:
    cash, bank = cumulative.dr("cash"), cumulative.dr("bank")
    return Position(cash=cash, bank=bank, cash_balance=cash + bank, receivables=cumulative.dr("receivable"),
                    payables=cumulative.cr("payable"), inventory=cumulative.dr("inventory"))


# --------------------------------------------------------------------------------------------- pricing
@dataclass(frozen=True)
class PricingInput:
    raw_materials: int = 0
    packaging: int = 0
    labor: int = 0
    delivery: int = 0
    operating: int = 0     # electricity, gas, water, equipment wear
    overhead: int = 0      # other overhead
    quantity: Decimal = Decimal(1)
    margin_pct: Decimal = Decimal(30)     # desired profit margin on the selling price
    price: int | None = None              # simulated selling price per unit (optional)
    rounding_step: int = 0                # round the suggested price UP to a multiple (e.g. 50 baisa)


@dataclass(frozen=True)
class PriceOutcome:
    price: int
    revenue: int
    profit_per_unit: int
    total_profit: int
    margin_pct: Decimal | None
    markup_pct: Decimal | None
    break_even_qty: int | None
    break_even_reason: str | None


@dataclass(frozen=True)
class PricingResult:
    total_cost: int
    variable_cost: int
    fixed_cost: int
    cost_per_unit: int
    variable_cost_per_unit: int
    break_even_price: int
    suggested: PriceOutcome
    simulated: PriceOutcome | None
    scenarios: list[tuple[Decimal, PriceOutcome]]


def _round_up_step(price: int, step: int) -> int:
    if step <= 1:
        return price
    return -(-price // step) * step


def _outcome(inp: PricingInput, price: int, total_cost: int, variable: int, fixed: int) -> PriceOutcome:
    q = inp.quantity
    revenue = round_baisa(Decimal(price) * q)
    total_profit = revenue - total_cost
    profit_per_unit = round_baisa(Decimal(price) - Decimal(total_cost) / q)
    contribution = Decimal(price) - Decimal(variable) / q
    if fixed == 0:
        beq, reason = None, "no_fixed_costs"
    elif contribution <= 0:
        beq, reason = None, "price_below_variable_cost"
    else:
        beq, reason = int((Decimal(fixed) / contribution).to_integral_value(rounding=ROUND_CEILING)), None
    return PriceOutcome(price=price, revenue=revenue, profit_per_unit=profit_per_unit, total_profit=total_profit,
                        margin_pct=pct(total_profit, revenue), markup_pct=pct(total_profit, total_cost),
                        break_even_qty=beq, break_even_reason=reason)


def price_for_margin(cost_exact: Decimal, margin_pct: Decimal, step: int = 0) -> int:
    if not (ZERO <= margin_pct < Decimal(95)):
        raise MoneyError("margin must be between 0 and 95%")
    return _round_up_step(ceil_baisa(cost_exact / (1 - margin_pct / HUNDRED)), step)


def pricing(inp: PricingInput) -> PricingResult:
    parts = [inp.raw_materials, inp.packaging, inp.labor, inp.delivery, inp.operating, inp.overhead]
    if any(p < 0 for p in parts):
        raise MoneyError("costs cannot be negative")
    q = inp.quantity
    if q <= 0:
        raise MoneyError("quantity must be positive")
    total = sum(parts)
    variable = inp.raw_materials + inp.packaging + inp.delivery     # scale with each unit produced
    fixed = inp.labor + inp.operating + inp.overhead                # per batch / period
    cost_exact = Decimal(total) / q
    suggested_price = price_for_margin(cost_exact, inp.margin_pct, inp.rounding_step)
    scenarios = [(Decimal(m), _outcome(inp, price_for_margin(cost_exact, Decimal(m), inp.rounding_step),
                                       total, variable, fixed)) for m in (10, 20, 30, 40, 50)]
    return PricingResult(
        total_cost=total, variable_cost=variable, fixed_cost=fixed, cost_per_unit=round_baisa(cost_exact),
        variable_cost_per_unit=round_baisa(Decimal(variable) / q), break_even_price=ceil_baisa(cost_exact),
        suggested=_outcome(inp, suggested_price, total, variable, fixed),
        simulated=_outcome(inp, inp.price, total, variable, fixed) if inp.price is not None else None,
        scenarios=scenarios)
