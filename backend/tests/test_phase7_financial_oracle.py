"""Phase 7 — independent financial accuracy audit.

A model-based test: random sequences of real API transactions are generated, and the expected figures are computed by
an independent oracle written here in plain Python (integers in baisa, Decimal for percentages). The oracle does NOT
use the ledger, the posting rules or any app function: it follows the accounting definitions directly. Every figure the
dashboard reports is then compared with the oracle, and the ledger is checked to balance and to reconcile.
"""

import random
import uuid
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal

import pytest

from tests.conftest import ONBOARDING

OPEN = "2026-04-"   # opening month: affects balances (position) but not the period P&L
PER = "2026-05-"
PERIOD = "period=custom&date_from=2026-05-01&date_to=2026-05-31"


def omr(baisa: int) -> str:
    return f"{baisa // 1000}.{baisa % 1000:03d}"


def pct1(num: int, den: int) -> str | None:
    if den == 0:
        return None
    return str((Decimal(num) * 100 / Decimal(den)).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP))


@dataclass
class Oracle:
    """Hand-written accounting expectations (period = May, position = cumulative to May 31)."""
    gross_sales: int = 0
    discounts: int = 0
    returns: int = 0
    other_income: int = 0
    cogs: int = 0
    expenses: int = 0
    cash_in: int = 0           # period receipts into cash+bank (owner capital included, transfers excluded)
    cash_out: int = 0
    money: int = 0             # cumulative cash + bank
    inventory: int = 0
    ar: dict = field(default_factory=dict)   # party -> outstanding receivable
    ap: dict = field(default_factory=dict)   # party -> outstanding payable
    txns: int = 0

    def flow(self, in_period: bool, amount: int) -> None:
        self.money += amount
        if in_period:
            if amount >= 0:
                self.cash_in += amount
            else:
                self.cash_out += -amount


async def owner(c):
    await c.register(email=f"oracle-{uuid.uuid4().hex[:8]}@example.com")
    b = (await c.post("/api/v1/businesses", json={**ONBOARDING, "name": "مشروع التدقيق"})).json()
    return f"/api/v1/businesses/{b['id']}"


async def post(c, base, **body):
    body.setdefault("idempotency_key", uuid.uuid4().hex)
    body.setdefault("allow_duplicate", True)
    r = await c.post(f"{base}/transactions", json=body)
    assert r.status_code == 201, (body, r.text)
    return r.json()["transaction"]


async def run_scenario(c, base, seed: int, n: int = 45) -> Oracle:
    rnd = random.Random(seed)  # noqa: S311 — reproducible test data, not security
    o = Oracle()
    cats = {x["key"]: x["id"] for x in (await c.get(f"{base}/categories?kind=expense")).json()}
    exp_keys = [k for k in ("packaging", "utilities", "rent", "transport", "marketing") if k in cats]
    # products with prices/costs chosen to exercise baisa rounding (x.xx5 values, fractional quantities)
    prods = []
    for i in range(3):
        price = rnd.choice([1250, 3335, 4500, 7125, 12000, 2995])
        cost = rnd.randrange(300, price, 5)
        p = (await c.post(f"{base}/products", json={"name": f"منتج {i}", "price": omr(price),
                                                     "unit_cost": omr(cost)})).json()
        prods.append((p["id"], price, cost))
    customers = ["أم أحمد", "سالم", "بيت الشيخ"]
    suppliers = ["مورد الطحين", "مورد العلب"]
    party_ids: dict[str, str] = {}
    paid_sales: list[tuple[str, str, int, int, int, str]] = []   # (txn id, product id, qty, price, cost, day)

    for _ in range(n):
        in_period = rnd.random() < 0.7
        day = f"{rnd.randrange(1, 29):02d}"
        d = (PER if in_period else OPEN) + day
        kind = rnd.choices(["sale_amt", "sale_items", "pay", "expense", "purchase", "supp_pay", "other", "capital",
                            "drawing", "transfer", "return"], [14, 12, 6, 8, 5, 3, 2, 2, 2, 2, 4])[0]
        method = rnd.choice(["cash", "bank_transfer"])
        if kind == "sale_amt":
            amt = rnd.randrange(1000, 60000, 5)
            who = rnd.choice(customers)
            paid = rnd.choice([amt, 0, rnd.randrange(0, amt, 5)])
            body = dict(type="sale", txn_date=d, amount=omr(amt), paid=omr(paid), payment_method=method)
            if paid < amt:
                body.update(party_id=party_ids[who]) if who in party_ids else body.update(party_name=who)
            t = await post(c, base, **body)
            if t.get("party_id"):
                party_ids.setdefault(who, t["party_id"])
            o.gross_sales += amt if in_period else 0
            o.flow(in_period, paid)
            if paid < amt:
                o.ar[who] = o.ar.get(who, 0) + amt - paid
        elif kind == "sale_items":
            pid, price, cost = rnd.choice(prods)
            qty = rnd.choice([Decimal(1), Decimal(2), Decimal(3), Decimal("0.5"), Decimal("1.25")])
            line = int((Decimal(price) * qty).quantize(Decimal(1), rounding=ROUND_HALF_UP))
            line_cost = int((Decimal(cost) * qty).quantize(Decimal(1), rounding=ROUND_HALF_UP))
            disc = rnd.choice([0, 0, 0, 500, 250])
            disc = min(disc, line // 2)
            t = await post(c, base, type="sale", txn_date=d, payment_method=method, discount=omr(disc),
                           items=[{"product_id": pid, "quantity": str(qty)}])
            assert t["total_baisa"] == line - disc, (t, line, disc)
            if in_period:
                o.gross_sales += line
                o.discounts += disc
                o.cogs += line_cost
            o.inventory -= line_cost
            o.flow(in_period, line - disc)
            if qty == qty.to_integral_value() and disc == 0:
                paid_sales.append((t["id"], pid, int(qty), price, cost, d))
        elif kind == "pay":
            owing = [(w, a) for w, a in o.ar.items() if a > 0]
            if not owing:
                continue
            who, bal = rnd.choice(owing)
            amt = rnd.choice([bal, max(5, (bal // 2) // 5 * 5)])
            await post(c, base, type="customer_payment", txn_date=d, amount=omr(amt), payment_method=method,
                       party_id=party_ids[who])
            o.ar[who] -= amt
            o.flow(in_period, amt)
        elif kind == "expense":
            amt = rnd.randrange(500, 25000, 5)
            await post(c, base, type="expense", txn_date=d, amount=omr(amt), payment_method=method,
                       category_id=cats[rnd.choice(exp_keys)])
            o.expenses += amt if in_period else 0
            o.flow(in_period, -amt)
        elif kind == "purchase":
            amt = rnd.randrange(2000, 40000, 5)
            who = rnd.choice(suppliers)
            paid = rnd.choice([amt, 0, rnd.randrange(0, amt, 5)])
            body = dict(type="purchase", txn_date=d, amount=omr(amt), paid=omr(paid), payment_method=method)
            if paid < amt:
                body.update(party_id=party_ids[who]) if who in party_ids else body.update(party_name=who)
            t = await post(c, base, **body)
            if t.get("party_id"):
                party_ids.setdefault(who, t["party_id"])
            o.inventory += amt
            o.flow(in_period, -paid)
            if paid < amt:
                o.ap[who] = o.ap.get(who, 0) + amt - paid
        elif kind == "supp_pay":
            owing = [(w, a) for w, a in o.ap.items() if a > 0]
            if not owing:
                continue
            who, bal = rnd.choice(owing)
            await post(c, base, type="supplier_payment", txn_date=d, amount=omr(bal), payment_method=method,
                       party_id=party_ids[who])
            o.ap[who] = 0
            o.flow(in_period, -bal)
        elif kind == "other":
            amt = rnd.randrange(500, 9000, 5)
            await post(c, base, type="other_income", txn_date=d, amount=omr(amt), payment_method=method)
            o.other_income += amt if in_period else 0
            o.flow(in_period, amt)
        elif kind == "capital":
            amt = rnd.randrange(10000, 100000, 1000)
            await post(c, base, type="owner_contribution", txn_date=d, amount=omr(amt), payment_method=method)
            o.flow(in_period, amt)
        elif kind == "drawing":
            amt = rnd.randrange(1000, 15000, 5)
            await post(c, base, type="owner_withdrawal", txn_date=d, amount=omr(amt), payment_method=method)
            o.flow(in_period, -amt)
        elif kind == "transfer":
            amt = rnd.randrange(1000, 20000, 5)
            to = "bank_transfer" if method == "cash" else "cash"
            await post(c, base, type="transfer", txn_date=d, amount=omr(amt), payment_method=method, transfer_to=to)
            # internal move: no effect on total money, not a receipt or a payment
        elif kind == "return":
            if not paid_sales:
                continue
            tid, pid, qty, price, cost, sd = paid_sales.pop(rnd.randrange(len(paid_sales)))
            rq = rnd.randrange(1, qty + 1)
            rd = max(sd, d)             # a return cannot precede its sale
            r_in = rd.startswith(PER)
            await post(c, base, type="sale_return", txn_date=rd, related_id=tid, payment_method=method,
                       items=[{"product_id": pid, "quantity": str(rq)}])
            amt, c_back = price * rq, cost * rq
            if r_in:
                o.returns += amt
                o.cogs -= c_back
            o.inventory += c_back
            o.flow(r_in, -amt)
            if rq < qty:
                paid_sales.append((tid, pid, qty - rq, price, cost, sd))
            in_period = r_in
        o.txns += 1 if in_period else 0
    return o


@pytest.mark.parametrize("seed", [1, 7, 42, 2026, 31337, 909])
async def test_dashboard_matches_independent_oracle(client, seed):
    base = await owner(client)
    o = await run_scenario(client, base, seed)
    d = (await client.get(f"{base}/dashboard?{PERIOD}")).json()
    p, pos = d["pnl"], d["position"]

    net_sales = o.gross_sales - o.discounts - o.returns
    total_revenue = net_sales + o.other_income
    gross_profit = net_sales - o.cogs
    net_profit = total_revenue - o.cogs - o.expenses
    assert p["gross_sales"] == o.gross_sales
    assert p["discounts"] == o.discounts
    assert p["returns"] == o.returns
    assert p["net_sales"] == net_sales
    assert p["other_income"] == o.other_income
    assert p["total_revenue"] == total_revenue
    assert p["cogs"] == o.cogs
    assert p["gross_profit"] == gross_profit
    assert p["expenses"] == o.expenses
    assert p["net_profit"] == net_profit
    assert p["gross_margin_pct"] == pct1(gross_profit, net_sales)
    assert p["net_margin_pct"] == pct1(net_profit, total_revenue)

    assert pos["cash_balance"] == pos["cash"] + pos["bank"] == o.money
    assert pos["receivables"] == sum(o.ar.values())
    assert pos["payables"] == sum(o.ap.values())
    assert pos["inventory"] == o.inventory
    assert d["cash_flow"] == {"cash_in_baisa": o.cash_in, "cash_out_baisa": o.cash_out,
                              "net_baisa": o.cash_in - o.cash_out}
    # the running balance of the trend ends on the closing money balance
    if d["trend"]:
        assert d["trend"][-1]["balance_baisa"] == o.money
    # monthly series agrees with the period P&L
    may = next(m for m in d["monthly"] if m["month"] == "2026-05")
    assert may["revenue_baisa"] == total_revenue and may["net_profit_baisa"] == net_profit
    # the double-entry ledger balances and the receivable control account reconciles with open items
    chk = (await client.get(f"{base}/ledger/check")).json()
    assert chk["balanced"] and chk["unbalanced_entries"] == 0 and chk["receivables_reconciled"]
    # parties: per-customer balances match the oracle
    for who, bal in o.ar.items():
        party = next(x for x in (await client.get(f"{base}/parties?kind=customer")).json() if x["name"] == who)
        assert party["receivable_baisa"] == bal, who
    # open items agree with the position
    items = (await client.get(f"{base}/open-items?direction=receivable")).json()
    assert sum(i["outstanding_baisa"] for i in items) == pos["receivables"]


async def test_omr_formatting_and_rejection_of_inexact_amounts(client):
    base = await owner(client)
    t = await post(client, base, type="sale", txn_date=PER + "02", amount="0.005", payment_method="cash")
    assert t["total_baisa"] == 5
    for bad in ("1.0005", "abc", "-1", "1e3", "NaN", "Infinity"):
        r = await client.post(f"{base}/transactions", json={"type": "sale", "txn_date": PER + "02", "amount": bad,
                                                             "payment_method": "cash", "idempotency_key": uuid.uuid4().hex})
        assert r.status_code == 422, (bad, r.text)
    r = await client.post(f"{base}/transactions", json={"type": "sale", "txn_date": PER + "02", "amount": 1.1,
                                                         "payment_method": "cash", "idempotency_key": uuid.uuid4().hex})
    assert r.status_code == 422      # JSON floats are refused: money is never a float


async def test_csv_export_and_pdf_totals_agree_with_dashboard(client):
    base = await owner(client)
    o = await run_scenario(client, base, seed=5, n=25)
    d = (await client.get(f"{base}/dashboard?{PERIOD}")).json()
    r = await client.get(f"{base}/transactions/export?date_from=2026-05-01&date_to=2026-05-31")
    assert r.status_code == 200
    import csv
    import io
    rows = list(csv.DictReader(io.StringIO(r.text.lstrip("﻿"))))
    assert rows, "export is empty"
    tcol = next(k for k in rows[0] if k.strip().lower() in ("type", "النوع"))
    total_col = next(k for k in rows[0] if "total" in k.lower() or "الإجمالي" in k)
    sales = [r for r in rows if r[tcol] in ("sale", "بيع")]
    exported = sum(int(Decimal(r[total_col]) * 1000) for r in sales)
    assert exported == o.gross_sales - o.discounts == d["pnl"]["gross_sales"] - d["pnl"]["discounts"]
    pdf = await client.get(f"{base}/reports/pdf?{PERIOD}&lang=ar")
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")


# ---------------------------------------------------------------------------------------- cross-surface
async def test_passport_agent_and_dashboard_report_the_same_numbers(client):
    """The same ledger feeds the dashboard, the agent's tools and the signed passport: figures must agree exactly."""
    from tests.test_ai_api import chat
    from tests.test_intel_api import month, setup

    base, cats = await setup(client, email="cross@example.com")
    box = (await client.post(f"{base}/products", json={"name": "علبة حلوى", "price": "4.750", "unit_cost": "1.905"})).json()
    for k in range(6, 0, -1):
        await post(client, base, type="sale", txn_date=month(k, 3), payment_method="cash",
                   items=[{"product_id": box["id"], "quantity": str(10 + k)}])
        await post(client, base, type="sale", txn_date=month(k, 4), amount=f"{20 + k}.125", paid="5",
                   payment_method="cash", party_name="قاعة الأفراح")
        await post(client, base, type="expense", txn_date=month(k, 8), amount=f"{11 + k}.330", category_id=cats["rent"])
        await post(client, base, type="purchase", txn_date=month(k, 9), amount="30", paid="10", party_name="مورد")
    await post(client, base, type="sale", txn_date=month(0, 1), amount="18", payment_method="cash")

    p = await client.post(f"{base}/passport", json={"months": 6})
    assert p.status_code == 201, p.text
    snap = p.json()["snapshot"] if "snapshot" in p.json() else p.json()["data"]
    sec = snap["sections"]
    months = [m["month"] for m in sec["revenue"]["monthly"]]
    d_from = months[0] + "-01"
    last = (await client.get(f"{base}/dashboard?period=custom&date_from={d_from}&date_to={month(1, 28)}")).json()
    # dashboard monthly series (12 months to the period end) vs passport months
    dm = {m["month"]: m for m in last["monthly"]}
    for m in sec["revenue"]["monthly"]:
        assert m["revenue_baisa"] == dm[m["month"]]["revenue_baisa"], m
    for m in sec["profit"]["monthly"]:
        assert m["net_profit_baisa"] == dm[m["month"]]["net_profit_baisa"], m
    # balances at the end of the last complete month
    import calendar
    y, mo = map(int, months[-1].split("-"))
    end = f"{months[-1]}-{calendar.monthrange(y, mo)[1]:02d}"
    pos = (await client.get(f"{base}/dashboard?period=custom&date_from={d_from}&date_to={end}")).json()["position"]
    fin = sec.get("financial_summary") or sec.get("summary") or next(
        v for v in sec.values() if isinstance(v, dict) and "receivables_end_baisa" in v)
    assert fin["receivables_end_baisa"] == pos["receivables"]
    assert fin["payables_end_baisa"] == pos["payables"]

    # the agent's status answer for this month quotes the dashboard's own figures
    now = (await client.get(f"{base}/dashboard?period=month")).json()
    r = await chat(client, base, "كيف وضع مشروعي هذا الشهر؟")
    msg = r["result"]["message"]
    st = next(c for c in msg["cards"] if c["kind"] == "status")
    assert st["revenue_baisa"] == now["pnl"]["total_revenue"]
    assert st["net_profit_baisa"] == now["pnl"]["net_profit"]
    assert st["expenses_baisa"] == now["pnl"]["cogs"] + now["pnl"]["expenses"]
    assert st["cash_balance_baisa"] == now["position"]["cash_balance"]
    assert st["receivables_baisa"] == now["position"]["receivables"]
    assert st["previous_revenue_baisa"] == now["previous_pnl"]["total_revenue"]
    # and the sentence the owner reads quotes those same figures in OMR with 3 decimals
    assert omr(now["pnl"]["total_revenue"]) in msg["content"]
    assert omr(now["position"]["cash_balance"]) in msg["content"]


# --------------------------------------------------------------------------------------------- pricing
def test_pricing_guarantees_hold_for_random_inputs():
    """Independent properties of the pricing engine over 3,000 random cases (no floats anywhere)."""
    from app.finance.calc import PricingInput, pricing

    rnd = random.Random(7)  # noqa: S311 — reproducible test data
    for _ in range(3000):
        q = Decimal(rnd.choice([1, 3, 7, 12, 20, 24, 50, 101])) / rnd.choice([1, 1, 1, 4])
        inp = PricingInput(raw_materials=rnd.randrange(0, 90000), packaging=rnd.randrange(0, 9000),
                           labor=rnd.randrange(0, 30000), delivery=rnd.randrange(0, 5000),
                           operating=rnd.randrange(0, 8000), overhead=rnd.randrange(0, 8000), quantity=q,
                           margin_pct=Decimal(rnd.randrange(0, 90)), rounding_step=rnd.choice([0, 0, 50, 100, 250]))
        total = inp.raw_materials + inp.packaging + inp.labor + inp.delivery + inp.operating + inp.overhead
        if total == 0:
            continue
        r = pricing(inp)
        assert r.total_cost == total
        # break-even price never under-recovers cost; it is the smallest baisa that does
        assert Decimal(r.break_even_price) * q >= total
        assert Decimal(r.break_even_price - 1) * q < total
        s = r.suggested
        # the suggested price reaches at least the requested margin on the selling price
        assert Decimal(s.price) * q * (1 - inp.margin_pct / 100) >= Decimal(total) - Decimal("0.5") * q
        assert s.margin_pct is None or s.margin_pct >= inp.margin_pct - Decimal("0.1")
        if inp.rounding_step > 1:
            assert s.price % inp.rounding_step == 0
        assert s.total_profit == s.revenue - total
        # at the break-even quantity, contribution covers the fixed costs
        if s.break_even_qty is not None:
            fixed = inp.labor + inp.operating + inp.overhead
            var_unit = Decimal(inp.raw_materials + inp.packaging + inp.delivery) / q
            assert (Decimal(s.price) - var_unit) * s.break_even_qty >= fixed
            assert (Decimal(s.price) - var_unit) * (s.break_even_qty - 1) < fixed
