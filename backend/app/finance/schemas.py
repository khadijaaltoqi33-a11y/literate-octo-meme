"""API schemas for the financial core. Amounts come in as strings (OMR, max 3 decimals) and go out as integer
baisa (`*_baisa`); the UI formats them. Floats are rejected at the boundary."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.core.money import MoneyError, parse_omr
from app.core.text import clean_text
from app.finance.calc import parse_qty
from app.models.finance import CATEGORY_KINDS, PARTY_KINDS, PRODUCT_KINDS, TXN_METHODS, TXN_TYPES

TxnType = Literal[TXN_TYPES]  # type: ignore[valid-type]
Method = Literal[TXN_METHODS]  # type: ignore[valid-type]
MAX_TXN_BAISA = 100_000_000 * 1000  # 100M OMR per document: sanity ceiling


def _money(v: object, *, allow_zero: bool = True) -> int:
    if v is None or v == "":
        return 0
    if isinstance(v, float):
        raise ValueError("send amounts as strings, e.g. \"12.500\"")
    try:
        b = parse_omr(v)  # type: ignore[arg-type]
    except MoneyError as e:
        raise ValueError(str(e)) from e
    if b < 0 or (b == 0 and not allow_zero) or b > MAX_TXN_BAISA:
        raise ValueError("amount out of range")
    return b


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


# --------------------------------------------------------------------------------------------- transactions
class TxnItemIn(Strict):
    product_id: uuid.UUID | None = None
    description: str = Field("", max_length=200)
    quantity: str = "1"
    unit_price: str | None = None  # None -> product's selling price (sales) / cost (purchases)

    @field_validator("quantity")
    @classmethod
    def _qty(cls, v: str) -> str:
        try:
            return str(parse_qty(v))
        except MoneyError as e:
            raise ValueError(str(e)) from e

    @field_validator("unit_price")
    @classmethod
    def _price(cls, v: str | None) -> str | None:
        if v is None:
            return None
        _money(v)
        return v

    @field_validator("description")
    @classmethod
    def _desc(cls, v: str) -> str:
        return clean_text(v, 200)


class AllocationIn(Strict):
    open_item_id: uuid.UUID
    amount: str

    @field_validator("amount")
    @classmethod
    def _amt(cls, v: str) -> str:
        _money(v, allow_zero=False)
        return v


class TxnIn(Strict):
    type: TxnType
    txn_date: date
    items: list[TxnItemIn] = Field(default_factory=list, max_length=100)
    amount: str | None = None          # for types without items (expense, payments, transfer, owner, ...)
    discount: str = "0"
    paid: str | None = None            # None -> fully paid (or 0 when payment_method = credit)
    payment_method: Method = "cash"
    transfer_to: Literal["cash", "bank_transfer"] | None = None
    party_id: uuid.UUID | None = None
    party_name: str | None = Field(None, max_length=120)  # create a new customer/supplier on the fly
    category_id: uuid.UUID | None = None
    description: str = Field("", max_length=500)
    related_id: uuid.UUID | None = None      # refund/return -> original sale/purchase
    allocations: list[AllocationIn] | None = None  # payments: which open items to settle (default oldest first)
    restock: bool = True
    due_date: date | None = None
    idempotency_key: str = Field(min_length=8, max_length=80, pattern=r"^[A-Za-z0-9:_\-.]+$")
    allow_duplicate: bool = False

    @field_validator("amount", "paid")
    @classmethod
    def _amounts(cls, v: str | None) -> str | None:
        if v is None:
            return None
        _money(v)
        return v

    @field_validator("discount")
    @classmethod
    def _disc(cls, v: str) -> str:
        _money(v)
        return v or "0"

    @field_validator("description")
    @classmethod
    def _d(cls, v: str) -> str:
        return clean_text(v, 500)

    @field_validator("party_name")
    @classmethod
    def _pn(cls, v: str | None) -> str | None:
        v = clean_text(v, 120) if v else None
        if v and any(c in v for c in "<>{}"):
            raise ValueError("invalid characters")
        return v or None


class TxnMetaIn(Strict):
    description: str | None = Field(None, max_length=500)
    category_id: uuid.UUID | None = None

    @field_validator("description")
    @classmethod
    def _d(cls, v: str | None) -> str | None:
        return clean_text(v, 500) if v is not None else None


class VoidIn(Strict):
    reason: str = Field(min_length=3, max_length=300)


class CorrectIn(Strict):
    reason: str = Field(min_length=3, max_length=300)
    replacement: TxnIn


class ItemOut(BaseModel):
    id: uuid.UUID
    product_id: uuid.UUID | None
    product_name: str | None
    description: str
    quantity: Decimal
    unit_price_baisa: int
    line_total_baisa: int
    unit_cost_baisa: int


class JournalLineOut(BaseModel):
    entry_kind: str
    account_code: str
    account_name_ar: str
    account_name_en: str
    debit_baisa: int
    credit_baisa: int


class AllocationOut(BaseModel):
    id: uuid.UUID
    open_item_id: uuid.UUID
    open_item_transaction_id: uuid.UUID
    open_item_transaction_seq: int
    source_transaction_id: uuid.UUID
    source_transaction_seq: int
    amount_baisa: int
    created_at: datetime
    reversed_at: datetime | None


class TxnOut(BaseModel):
    id: uuid.UUID
    business_id: uuid.UUID
    seq: int
    type: str
    status: str
    txn_date: date
    party_id: uuid.UUID | None
    party_name: str | None
    category_id: uuid.UUID | None
    category_name_ar: str | None
    category_name_en: str | None
    # first line, flattened for list views (product/service, quantity, unit price)
    product_name: str | None
    quantity: Decimal | None
    unit_price_baisa: int | None
    items_count: int
    subtotal_baisa: int
    discount_baisa: int
    total_baisa: int
    paid_now_baisa: int
    paid_total_baisa: int          # paid now + later payments/credits applied
    outstanding_baisa: int         # still owed (receivable/payable) — 0 when fully settled or not on credit
    payment_method: str
    transfer_to: str | None
    description: str
    source: str
    confirmation_status: str       # confirmed | voided (unconfirmed proposals never reach this table)
    confirmed_at: datetime
    related_id: uuid.UUID | None
    supersedes_id: uuid.UUID | None
    superseded_by_id: uuid.UUID | None = None
    voided_at: datetime | None
    void_reason: str | None
    created_at: datetime


class TxnDetailOut(TxnOut):
    items: list[ItemOut]
    journal: list[JournalLineOut]
    allocations_received: list[AllocationOut]   # payments/credits applied to this document
    allocations_made: list[AllocationOut]       # open items this payment/return settled
    open_item_id: uuid.UUID | None
    due_date: date | None
    history: list[dict]


class TxnCreateOut(BaseModel):
    transaction: TxnDetailOut
    replayed: bool = False


class TxnPage(BaseModel):
    items: list[TxnOut]
    total: int
    limit: int
    offset: int
    sum_total_baisa: int


# --------------------------------------------------------------------------------------------- products
class ProductIn(Strict):
    name: str = Field(min_length=1, max_length=120)
    kind: Literal[PRODUCT_KINDS] = "product"  # type: ignore[valid-type]
    category: str | None = Field(None, max_length=60)
    unit: str = Field("piece", max_length=20)
    description: str = Field("", max_length=1000)
    price: str = "0"
    unit_cost: str = "0"
    track_inventory: bool = False
    stock_qty: str | None = None
    aliases: list[str] = Field(default_factory=list, max_length=20)

    @field_validator("name", "category", "unit")
    @classmethod
    def _txt(cls, v: str | None) -> str | None:
        if v is None:
            return None
        v = clean_text(v, 120)
        if any(c in v for c in "<>{}"):
            raise ValueError("invalid characters")
        return v or None

    @field_validator("price", "unit_cost")
    @classmethod
    def _m(cls, v: str) -> str:
        _money(v)
        return v or "0"

    @field_validator("stock_qty")
    @classmethod
    def _s(cls, v: str | None) -> str | None:
        if v in (None, ""):
            return None
        s = v.strip().translate(str.maketrans("٠١٢٣٤٥٦٧٨٩٫", "0123456789."))
        try:
            d = Decimal(s)
        except Exception as e:
            raise ValueError("invalid quantity") from e
        if not d.is_finite() or d < 0 or d > Decimal(1_000_000) or d != d.quantize(Decimal("0.001")):
            raise ValueError("invalid quantity")
        return str(d.quantize(Decimal("0.001")))

    @field_validator("aliases")
    @classmethod
    def _al(cls, v: list[str]) -> list[str]:
        out = []
        for a in v:
            a = clean_text(a, 120)
            if a and not any(c in a for c in "<>{}"):
                out.append(a)
        return out


class ProductOut(BaseModel):
    id: uuid.UUID
    kind: str
    name: str
    category: str | None
    unit: str
    description: str
    price_baisa: int
    unit_cost_baisa: int
    unit_margin_baisa: int
    unit_margin_pct: Decimal | None
    track_inventory: bool
    stock_qty: Decimal | None
    archived: bool
    aliases: list[str]
    created_at: datetime


class ProductStats(BaseModel):
    product_id: uuid.UUID | None
    name: str
    quantity_sold: Decimal
    revenue_baisa: int       # net of returns and of the pro-rata share of document discounts
    cost_baisa: int
    profit_baisa: int
    margin_pct: Decimal | None
    transactions: int


class ProductDetailOut(ProductOut):
    stats: ProductStats
    history: list[dict]
    can_delete: bool


# --------------------------------------------------------------------------------------------- parties / categories
class PartyIn(Strict):
    name: str = Field(min_length=1, max_length=120)
    kind: Literal[PARTY_KINDS] = "customer"  # type: ignore[valid-type]
    phone: str | None = Field(None, max_length=20)
    notes: str = Field("", max_length=1000)

    @field_validator("name")
    @classmethod
    def _n(cls, v: str) -> str:
        v = clean_text(v, 120)
        if not v or any(c in v for c in "<>{}"):
            raise ValueError("invalid name")
        return v

    @field_validator("phone")
    @classmethod
    def _p(cls, v: str | None) -> str | None:
        if not v:
            return None
        s = v.strip().translate(str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789")).replace(" ", "").replace("-", "")
        if not s.lstrip("+").isdigit() or not 7 <= len(s.lstrip("+")) <= 15:
            raise ValueError("invalid phone")
        return s


class PartyOut(BaseModel):
    id: uuid.UUID
    kind: str
    name: str
    phone: str | None
    notes: str
    archived: bool
    receivable_baisa: int   # they owe the business
    payable_baisa: int      # the business owes them
    open_items: int
    created_at: datetime


class OpenItemOut(BaseModel):
    id: uuid.UUID
    transaction_id: uuid.UUID
    transaction_seq: int
    transaction_type: str
    txn_date: date
    due_date: date | None
    party_id: uuid.UUID
    party_name: str
    direction: str
    original_baisa: int
    outstanding_baisa: int
    status: str
    age_days: int


class CategoryIn(Strict):
    kind: Literal[CATEGORY_KINDS]  # type: ignore[valid-type]
    name_ar: str = Field(min_length=1, max_length=60)
    name_en: str | None = Field(None, max_length=60)

    @field_validator("name_ar", "name_en")
    @classmethod
    def _n(cls, v: str | None) -> str | None:
        if v is None:
            return None
        v = clean_text(v, 60)
        if any(c in v for c in "<>{}"):
            raise ValueError("invalid characters")
        return v


class CategoryOut(BaseModel):
    id: uuid.UUID
    kind: str
    key: str | None
    name_ar: str
    name_en: str
    is_system: bool


# --------------------------------------------------------------------------------------------- pricing
class PricingIn(Strict):
    raw_materials: str = "0"
    packaging: str = "0"
    labor: str = "0"
    delivery: str = "0"
    operating: str = "0"
    overhead: str = "0"
    quantity: str = "1"
    margin_pct: str = "30"
    price: str | None = None
    rounding_step: str = "0"

    @field_validator("raw_materials", "packaging", "labor", "delivery", "operating", "overhead", "rounding_step")
    @classmethod
    def _m(cls, v: str) -> str:
        _money(v)
        return v or "0"

    @field_validator("price")
    @classmethod
    def _p(cls, v: str | None) -> str | None:
        if v in (None, ""):
            return None
        _money(v)
        return v

    @field_validator("quantity")
    @classmethod
    def _q(cls, v: str) -> str:
        try:
            return str(parse_qty(v))
        except MoneyError as e:
            raise ValueError(str(e)) from e

    @field_validator("margin_pct")
    @classmethod
    def _mp(cls, v: str) -> str:
        try:
            d = Decimal(v.strip().translate(str.maketrans("٠١٢٣٤٥٦٧٨٩٫", "0123456789.")))
        except Exception as e:
            raise ValueError("invalid margin") from e
        if not d.is_finite() or d < 0 or d >= 95 or d != d.quantize(Decimal("0.1")):
            raise ValueError("margin must be between 0 and 94.9 (one decimal)")
        return str(d)


class PriceOutcomeOut(BaseModel):
    price_baisa: int
    revenue_baisa: int
    profit_per_unit_baisa: int
    total_profit_baisa: int
    margin_pct: Decimal | None
    markup_pct: Decimal | None
    break_even_qty: int | None
    break_even_reason: str | None


class PricingOut(BaseModel):
    total_cost_baisa: int
    variable_cost_baisa: int
    fixed_cost_baisa: int
    cost_per_unit_baisa: int
    variable_cost_per_unit_baisa: int
    break_even_price_baisa: int
    quantity: Decimal
    margin_pct: Decimal
    suggested: PriceOutcomeOut
    simulated: PriceOutcomeOut | None
    scenarios: list[dict]
