"""Core financial models (Phase 2).

Design (see docs/DATABASE_DESIGN.md §3.2):
* Every amount is BIGINT baisa (1 OMR = 1000). Quantities are NUMERIC(12,3). No floats anywhere.
* Every table carries `business_id` and is protected by PostgreSQL RLS (migration 0002).
* Child rows reference parents through *composite* foreign keys (business_id, id) so a row can never point
  at a record of another business, even through a bug in application code.
* `transactions` is the business document the user sees (sale, purchase, expense, ...). Each confirmed
  transaction produces exactly one balanced double-entry `journal_entries` row; voiding adds a reversal entry.
  Journal rows are append-only (no UPDATE/DELETE grants + trigger).
* Receivables/payables are `open_items` (one per credit transaction); partial payments are
  `payment_allocations` against them. Sales / purchases / expenses / other income / refunds are transaction
  types, not separate tables: one source of truth, no drift between copies.
"""

import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, Timestamps, UUIDPk, in_check, utcnow

ACCOUNT_TYPES = ("asset", "liability", "equity", "revenue", "contra_revenue", "expense")
ACCOUNT_SUBTYPES = ("cash", "bank", "receivable", "inventory", "payable", "owner_capital", "owner_drawings",
                    "sales", "sales_discounts", "sales_returns", "other_income", "cogs", "opex")
CATEGORY_KINDS = ("expense", "income")
PRODUCT_KINDS = ("product", "service")
PARTY_KINDS = ("customer", "supplier", "both")
TXN_TYPES = ("sale", "purchase", "expense", "other_income", "sale_return", "purchase_return",
             "customer_payment", "supplier_payment", "transfer", "owner_contribution", "owner_withdrawal")
TXN_STATUSES = ("confirmed", "voided")
TXN_SOURCES = ("manual", "import", "demo", "agent_text", "agent_voice")
TXN_METHODS = ("cash", "bank_transfer", "credit")
OPEN_DIRECTIONS = ("receivable", "payable")
OPEN_STATUSES = ("open", "partial", "settled", "cancelled")
ENTRY_KINDS = ("original", "reversal")


def _bid() -> Mapped[uuid.UUID]:
    return mapped_column(UUID(as_uuid=True), ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False)


class Account(UUIDPk, Base):
    """Simplified chart of accounts, created automatically for every business (system accounts)."""
    __tablename__ = "accounts"
    __table_args__ = (
        UniqueConstraint("business_id", "id", name="uq_accounts_business_id_id"),
        UniqueConstraint("business_id", "code", name="uq_accounts_business_code"),
        UniqueConstraint("business_id", "subtype", name="uq_accounts_business_subtype"),
        CheckConstraint(in_check("type", ACCOUNT_TYPES), name="type"),
        CheckConstraint(in_check("subtype", ACCOUNT_SUBTYPES), name="subtype"),
    )
    business_id: Mapped[uuid.UUID] = _bid()
    code: Mapped[str] = mapped_column(String(10))
    name_ar: Mapped[str] = mapped_column(String(80))
    name_en: Mapped[str] = mapped_column(String(80))
    type: Mapped[str] = mapped_column(String(20))
    subtype: Mapped[str] = mapped_column(String(20))
    is_system: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")


class Category(UUIDPk, Timestamps, Base):
    """Expense / other-income categories. System ones are seeded per business; owners may add their own."""
    __tablename__ = "categories"
    __table_args__ = (
        UniqueConstraint("business_id", "id", name="uq_categories_business_id_id"),
        CheckConstraint(in_check("kind", CATEGORY_KINDS), name="kind"),
        Index("uq_categories_business_kind_name", "business_id", "kind", text("lower(name_ar)"), unique=True,
              postgresql_where=text("archived_at IS NULL")),
    )
    business_id: Mapped[uuid.UUID] = _bid()
    kind: Mapped[str] = mapped_column(String(10))
    key: Mapped[str | None] = mapped_column(String(30))  # stable key for system categories
    name_ar: Mapped[str] = mapped_column(String(60))
    name_en: Mapped[str] = mapped_column(String(60))
    is_system: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Product(UUIDPk, Timestamps, Base):
    __tablename__ = "products"
    __table_args__ = (
        UniqueConstraint("business_id", "id", name="uq_products_business_id_id"),
        CheckConstraint(in_check("kind", PRODUCT_KINDS), name="kind"),
        CheckConstraint("price_baisa >= 0", name="price_nonneg"),
        CheckConstraint("unit_cost_baisa >= 0", name="cost_nonneg"),
        CheckConstraint("NOT track_inventory OR stock_qty IS NOT NULL", name="stock_when_tracked"),
        CheckConstraint("NOT (kind = 'service' AND track_inventory)", name="service_no_stock"),
        CheckConstraint("stock_qty IS NULL OR stock_qty >= 0", name="stock_nonneg"),
        Index("uq_products_business_name", "business_id", "name_normalized", unique=True,
              postgresql_where=text("archived_at IS NULL")),
        Index("ix_products_business_category", "business_id", "category"),
    )
    business_id: Mapped[uuid.UUID] = _bid()
    kind: Mapped[str] = mapped_column(String(10), default="product")
    name: Mapped[str] = mapped_column(String(120))
    name_normalized: Mapped[str] = mapped_column(String(120))
    category: Mapped[str | None] = mapped_column(String(60))
    unit: Mapped[str] = mapped_column(String(20), default="piece")
    description: Mapped[str] = mapped_column(Text, default="", server_default="")
    price_baisa: Mapped[int] = mapped_column(BigInteger, default=0)
    unit_cost_baisa: Mapped[int] = mapped_column(BigInteger, default=0)
    track_inventory: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    stock_qty: Mapped[Decimal | None] = mapped_column(Numeric(12, 3))
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))


class ProductAlias(UUIDPk, Base):
    """Alternative names (dialect, abbreviations) used to match free text to a product."""
    __tablename__ = "product_aliases"
    __table_args__ = (
        ForeignKeyConstraint(["business_id", "product_id"], ["products.business_id", "products.id"],
                             ondelete="CASCADE", name="fk_product_aliases_product"),
        UniqueConstraint("business_id", "alias_normalized", name="uq_product_aliases_business_alias"),
    )
    business_id: Mapped[uuid.UUID] = _bid()
    product_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    alias: Mapped[str] = mapped_column(String(120))
    alias_normalized: Mapped[str] = mapped_column(String(120))


class Party(UUIDPk, Timestamps, Base):
    """Customers and suppliers (one table; kind = customer | supplier | both)."""
    __tablename__ = "parties"
    __table_args__ = (
        UniqueConstraint("business_id", "id", name="uq_parties_business_id_id"),
        CheckConstraint(in_check("kind", PARTY_KINDS), name="kind"),
        Index("ix_parties_business_name", "business_id", "name_normalized"),
        Index("ix_parties_name_trgm", "name_normalized", postgresql_using="gin",
              postgresql_ops={"name_normalized": "gin_trgm_ops"}),
    )
    business_id: Mapped[uuid.UUID] = _bid()
    kind: Mapped[str] = mapped_column(String(10))
    name: Mapped[str] = mapped_column(String(120))
    name_normalized: Mapped[str] = mapped_column(String(120))
    phone: Mapped[str | None] = mapped_column(String(20))
    notes: Mapped[str] = mapped_column(Text, default="", server_default="")
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Transaction(UUIDPk, Timestamps, Base):
    __tablename__ = "transactions"
    __table_args__ = (
        UniqueConstraint("business_id", "id", name="uq_transactions_business_id_id"),
        UniqueConstraint("business_id", "seq", name="uq_transactions_business_seq"),
        ForeignKeyConstraint(["business_id", "party_id"], ["parties.business_id", "parties.id"],
                             name="fk_transactions_party"),
        ForeignKeyConstraint(["business_id", "category_id"], ["categories.business_id", "categories.id"],
                             name="fk_transactions_category"),
        ForeignKeyConstraint(["business_id", "related_id"], ["transactions.business_id", "transactions.id"],
                             name="fk_transactions_related"),
        ForeignKeyConstraint(["business_id", "supersedes_id"], ["transactions.business_id", "transactions.id"],
                             name="fk_transactions_supersedes"),
        CheckConstraint(in_check("type", TXN_TYPES), name="type"),
        CheckConstraint(in_check("status", TXN_STATUSES), name="status"),
        CheckConstraint(in_check("source", TXN_SOURCES), name="source"),
        CheckConstraint(in_check("payment_method", TXN_METHODS), name="payment_method"),
        CheckConstraint("transfer_to IS NULL OR transfer_to IN ('cash','bank_transfer')", name="transfer_to"),
        CheckConstraint("subtotal_baisa >= 0 AND discount_baisa >= 0 AND discount_baisa <= subtotal_baisa",
                        name="amounts_nonneg"),
        CheckConstraint("total_baisa = subtotal_baisa - discount_baisa", name="total_formula"),
        CheckConstraint("total_baisa > 0", name="total_positive"),
        CheckConstraint("paid_now_baisa >= 0 AND paid_now_baisa <= total_baisa", name="paid_range"),
        CheckConstraint("(payment_method = 'credit') = (paid_now_baisa = 0)", name="credit_means_unpaid"),
        CheckConstraint("(status = 'voided') = (voided_at IS NOT NULL)", name="void_consistency"),
        Index("ix_transactions_business_date", "business_id", "txn_date"),
        Index("ix_transactions_business_type_date", "business_id", "type", "txn_date"),
        Index("ix_transactions_business_party", "business_id", "party_id"),
        Index("ix_transactions_business_category", "business_id", "category_id"),
        Index("uq_transactions_business_idem", "business_id", "idempotency_key", unique=True,
              postgresql_where=text("idempotency_key IS NOT NULL")),
    )
    business_id: Mapped[uuid.UUID] = _bid()
    seq: Mapped[int] = mapped_column(Integer)  # human-friendly number per business (#123)
    type: Mapped[str] = mapped_column(String(20))
    status: Mapped[str] = mapped_column(String(10), default="confirmed", server_default="confirmed")
    txn_date: Mapped[date] = mapped_column(Date)
    party_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    category_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    subtotal_baisa: Mapped[int] = mapped_column(BigInteger)
    discount_baisa: Mapped[int] = mapped_column(BigInteger, default=0, server_default="0")
    total_baisa: Mapped[int] = mapped_column(BigInteger)
    paid_now_baisa: Mapped[int] = mapped_column(BigInteger)
    payment_method: Mapped[str] = mapped_column(String(15))
    transfer_to: Mapped[str | None] = mapped_column(String(15))
    description: Mapped[str] = mapped_column(Text, default="", server_default="")
    source: Mapped[str] = mapped_column(String(15), default="manual", server_default="manual")
    idempotency_key: Mapped[str | None] = mapped_column(String(80))
    request_hash: Mapped[str | None] = mapped_column(String(64))
    related_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))     # refund -> original sale/purchase
    supersedes_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))  # correction -> voided original
    confirmed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    created_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    voided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    voided_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    void_reason: Mapped[str | None] = mapped_column(String(300))


class TransactionItem(UUIDPk, Base):
    __tablename__ = "transaction_items"
    __table_args__ = (
        ForeignKeyConstraint(["business_id", "transaction_id"], ["transactions.business_id", "transactions.id"],
                             ondelete="CASCADE", name="fk_transaction_items_transaction"),
        ForeignKeyConstraint(["business_id", "product_id"], ["products.business_id", "products.id"],
                             name="fk_transaction_items_product"),
        CheckConstraint("quantity > 0", name="qty_positive"),
        CheckConstraint("unit_price_baisa >= 0 AND unit_cost_baisa >= 0 AND line_total_baisa >= 0", name="nonneg"),
        Index("ix_transaction_items_business_product", "business_id", "product_id"),
        Index("ix_transaction_items_transaction", "transaction_id"),
    )
    business_id: Mapped[uuid.UUID] = _bid()
    transaction_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    position: Mapped[int] = mapped_column(Integer, default=0)
    product_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    description: Mapped[str] = mapped_column(String(200), default="")
    quantity: Mapped[Decimal] = mapped_column(Numeric(12, 3))
    unit_price_baisa: Mapped[int] = mapped_column(BigInteger)
    line_total_baisa: Mapped[int] = mapped_column(BigInteger)
    unit_cost_baisa: Mapped[int] = mapped_column(BigInteger, default=0)  # cost snapshot at the time of the sale


class JournalEntry(UUIDPk, Base):
    __tablename__ = "journal_entries"
    __table_args__ = (
        UniqueConstraint("business_id", "id", name="uq_journal_entries_business_id_id"),
        ForeignKeyConstraint(["business_id", "transaction_id"], ["transactions.business_id", "transactions.id"],
                             name="fk_journal_entries_transaction"),
        CheckConstraint(in_check("kind", ENTRY_KINDS), name="kind"),
        Index("uq_journal_entries_txn_kind", "transaction_id", "kind", unique=True),
        Index("ix_journal_entries_business_date", "business_id", "entry_date"),
    )
    business_id: Mapped[uuid.UUID] = _bid()
    transaction_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    kind: Mapped[str] = mapped_column(String(10), default="original")
    entry_date: Mapped[date] = mapped_column(Date)
    memo: Mapped[str] = mapped_column(String(200), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class JournalLine(UUIDPk, Base):
    __tablename__ = "journal_lines"
    __table_args__ = (
        ForeignKeyConstraint(["business_id", "entry_id"], ["journal_entries.business_id", "journal_entries.id"],
                             name="fk_journal_lines_entry"),
        ForeignKeyConstraint(["business_id", "account_id"], ["accounts.business_id", "accounts.id"],
                             name="fk_journal_lines_account"),
        ForeignKeyConstraint(["business_id", "party_id"], ["parties.business_id", "parties.id"],
                             name="fk_journal_lines_party"),
        CheckConstraint("debit_baisa >= 0 AND credit_baisa >= 0", name="nonneg"),
        CheckConstraint("(debit_baisa = 0) <> (credit_baisa = 0)", name="one_side"),
        Index("ix_journal_lines_business_account", "business_id", "account_id"),
        Index("ix_journal_lines_entry", "entry_id"),
    )
    business_id: Mapped[uuid.UUID] = _bid()
    entry_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    account_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    party_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    debit_baisa: Mapped[int] = mapped_column(BigInteger, default=0)
    credit_baisa: Mapped[int] = mapped_column(BigInteger, default=0)


class OpenItem(UUIDPk, Base):
    """A receivable (customer owes us) or payable (we owe a supplier), born from one credit transaction."""
    __tablename__ = "open_items"
    __table_args__ = (
        UniqueConstraint("business_id", "id", name="uq_open_items_business_id_id"),
        UniqueConstraint("transaction_id", name="uq_open_items_transaction"),
        ForeignKeyConstraint(["business_id", "transaction_id"], ["transactions.business_id", "transactions.id"],
                             name="fk_open_items_transaction"),
        ForeignKeyConstraint(["business_id", "party_id"], ["parties.business_id", "parties.id"],
                             name="fk_open_items_party"),
        CheckConstraint(in_check("direction", OPEN_DIRECTIONS), name="direction"),
        CheckConstraint(in_check("status", OPEN_STATUSES), name="status"),
        CheckConstraint("original_baisa > 0", name="original_positive"),
        CheckConstraint("outstanding_baisa >= 0 AND outstanding_baisa <= original_baisa", name="outstanding_range"),
        CheckConstraint("(outstanding_baisa = 0) = (status IN ('settled','cancelled'))", name="status_consistency"),
        Index("ix_open_items_business_dir_status", "business_id", "direction", "status", "due_date"),
        Index("ix_open_items_business_party", "business_id", "party_id"),
    )
    business_id: Mapped[uuid.UUID] = _bid()
    transaction_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    party_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    direction: Mapped[str] = mapped_column(String(10))
    original_baisa: Mapped[int] = mapped_column(BigInteger)
    outstanding_baisa: Mapped[int] = mapped_column(BigInteger)
    due_date: Mapped[date | None] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(10), default="open")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class Payment(UUIDPk, Base):
    """A customer collection or supplier payment (its own transaction of type customer_/supplier_payment)."""
    __tablename__ = "payments"
    __table_args__ = (
        UniqueConstraint("business_id", "id", name="uq_payments_business_id_id"),
        UniqueConstraint("transaction_id", name="uq_payments_transaction"),
        ForeignKeyConstraint(["business_id", "transaction_id"], ["transactions.business_id", "transactions.id"],
                             name="fk_payments_transaction"),
        ForeignKeyConstraint(["business_id", "party_id"], ["parties.business_id", "parties.id"],
                             name="fk_payments_party"),
        CheckConstraint(in_check("direction", OPEN_DIRECTIONS), name="direction"),
        CheckConstraint("amount_baisa > 0", name="amount_positive"),
        CheckConstraint("method IN ('cash','bank_transfer')", name="method"),
    )
    business_id: Mapped[uuid.UUID] = _bid()
    transaction_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    party_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    direction: Mapped[str] = mapped_column(String(10))
    amount_baisa: Mapped[int] = mapped_column(BigInteger)
    method: Mapped[str] = mapped_column(String(15))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class PaymentAllocation(UUIDPk, Base):
    """Settles (part of) an open item. Source = a payment transaction or a refund/return transaction.
    Never deleted: when the source is voided the allocation is marked reversed and the open item restored."""
    __tablename__ = "payment_allocations"
    __table_args__ = (
        ForeignKeyConstraint(["business_id", "open_item_id"], ["open_items.business_id", "open_items.id"],
                             name="fk_payment_allocations_open_item"),
        ForeignKeyConstraint(["business_id", "source_transaction_id"],
                             ["transactions.business_id", "transactions.id"], name="fk_payment_allocations_source"),
        CheckConstraint("amount_baisa > 0", name="amount_positive"),
        Index("ix_payment_allocations_open_item", "open_item_id"),
        Index("ix_payment_allocations_source", "source_transaction_id"),
    )
    business_id: Mapped[uuid.UUID] = _bid()
    open_item_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    source_transaction_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    amount_baisa: Mapped[int] = mapped_column(BigInteger)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, server_default=func.now())
    reversed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
