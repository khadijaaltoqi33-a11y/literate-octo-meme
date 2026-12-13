"""Double-entry posting rules (pure). Every transaction type maps to one balanced set of journal lines.

Notation: S = subtotal, D = discount, T = total = S - D, P = paid now, O = T - P (outstanding / credit part),
C = cost of the goods (sum of quantity x unit cost snapshot).

| type               | debit                                        | credit                                   |
|--------------------|----------------------------------------------|------------------------------------------|
| sale               | money P, receivable O, sales_discounts D, cogs C | sales S, inventory C                 |
| sale_return        | sales_returns T, inventory C (if restocked)  | money P, receivable O, cogs C            |
| purchase           | inventory T                                  | money P, payable O                       |
| purchase_return    | money P, payable O                           | inventory T                              |
| expense            | opex T                                       | money P, payable O                       |
| other_income       | money P, receivable O                        | other_income T                           |
| customer_payment   | money T                                      | receivable T                             |
| supplier_payment   | payable T                                    | money T                                  |
| transfer           | money(to) T                                  | money(from) T                            |
| owner_contribution | money T                                      | owner_capital T                          |
| owner_withdrawal   | owner_drawings T                             | money T                                  |

"money" is the `cash` account for payment_method=cash and `bank` for bank_transfer.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass


@dataclass(frozen=True)
class Line:
    subtype: str
    debit: int = 0
    credit: int = 0
    party_id: uuid.UUID | None = None


class PostingError(ValueError):
    pass


def money_account(method: str) -> str:
    if method == "cash":
        return "cash"
    if method == "bank_transfer":
        return "bank"
    raise PostingError(f"no money account for method {method!r}")


def build_lines(*, type: str, subtotal: int, discount: int, paid: int, method: str, cost: int = 0,  # noqa: A002
                party_id: uuid.UUID | None = None, transfer_to: str | None = None,
                restock: bool = True) -> list[Line]:
    total = subtotal - discount
    out = total - paid
    if total <= 0 or paid < 0 or paid > total or discount < 0 or cost < 0:
        raise PostingError("invalid amounts")
    m = money_account(method) if paid > 0 else None
    lines: list[Line] = []

    def dr(sub: str, amt: int, party: uuid.UUID | None = None) -> None:
        if amt:
            lines.append(Line(sub, debit=amt, party_id=party))

    def cr(sub: str, amt: int, party: uuid.UUID | None = None) -> None:
        if amt:
            lines.append(Line(sub, credit=amt, party_id=party))

    if type == "sale":
        if m:
            dr(m, paid)
        dr("receivable", out, party_id)
        dr("sales_discounts", discount)
        cr("sales", subtotal)
        dr("cogs", cost)
        cr("inventory", cost)
    elif type == "sale_return":
        if discount:
            raise PostingError("returns do not take a discount")
        dr("sales_returns", total)
        if m:
            cr(m, paid)
        cr("receivable", out, party_id)
        if restock:
            dr("inventory", cost)
            cr("cogs", cost)
    elif type == "purchase":
        dr("inventory", total)
        if m:
            cr(m, paid)
        cr("payable", out, party_id)
    elif type == "purchase_return":
        if discount:
            raise PostingError("returns do not take a discount")
        if m:
            dr(m, paid)
        dr("payable", out, party_id)
        cr("inventory", total)
    elif type == "expense":
        dr("opex", total)
        if m:
            cr(m, paid)
        cr("payable", out, party_id)
    elif type == "other_income":
        if m:
            dr(m, paid)
        dr("receivable", out, party_id)
        cr("other_income", total)
    elif type in ("customer_payment", "supplier_payment", "transfer", "owner_contribution", "owner_withdrawal"):
        if out != 0 or discount:
            raise PostingError(f"{type} must be fully paid and has no discount")
        assert m is not None
        if type == "customer_payment":
            dr(m, total)
            cr("receivable", total, party_id)
        elif type == "supplier_payment":
            dr("payable", total, party_id)
            cr(m, total)
        elif type == "transfer":
            to = money_account(transfer_to or "")
            if to == m:
                raise PostingError("transfer source and destination must differ")
            dr(to, total)
            cr(m, total)
        elif type == "owner_contribution":
            dr(m, total)
            cr("owner_capital", total)
        else:
            dr("owner_drawings", total)
            cr(m, total)
    else:
        raise PostingError(f"unknown transaction type {type!r}")

    if sum(ln.debit for ln in lines) != sum(ln.credit for ln in lines):  # pragma: no cover - guarded by tests
        raise PostingError("unbalanced posting")
    return lines


def reverse(lines: list[Line]) -> list[Line]:
    """Reversal entry: swap debit and credit on every line."""
    return [Line(ln.subtype, debit=ln.credit, credit=ln.debit, party_id=ln.party_id) for ln in lines]
