"""Transaction service: create (idempotent), void (reversal entry), correct (void + re-enter), edit metadata,
list/search, detail. All writes happen inside one DB transaction and are audited."""

from __future__ import annotations

import hashlib
import json
import uuid
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

from sqlalchemy import Select, String, and_, cast, exists, func, or_, select, text
from sqlalchemy.exc import IntegrityError

from app.audit.service import audit
from app.core.errors import AppError
from app.core.money import parse_omr
from app.core.text import contains_pattern, normalize_name
from app.finance import posting
from app.finance.calc import line_total
from app.finance.chart import account_ids
from app.finance.deps import Ctx
from app.finance.schemas import (
    AllocationOut,
    ItemOut,
    JournalLineOut,
    TxnDetailOut,
    TxnIn,
    TxnMetaIn,
    TxnOut,
    TxnPage,
)
from app.models import (
    Account,
    AuditLog,
    Category,
    JournalEntry,
    JournalLine,
    OpenItem,
    Party,
    Payment,
    PaymentAllocation,
    Product,
    Transaction,
    TransactionItem,
)

# Ledger joins carry the business on both sides so the planner uses the per-business date index on entries
# (constant propagation), independently of row-level security.
ENTRY_ON = (JournalEntry.id == JournalLine.entry_id) & (JournalEntry.business_id == JournalLine.business_id)


MUSCAT = timedelta(hours=4)  # Asia/Muscat, UTC+4, no DST
DUPLICATE_WINDOW = timedelta(minutes=2)

ITEM_TYPES = {"sale", "purchase", "sale_return", "purchase_return"}
CREDIT_TYPES = {"sale": "receivable", "other_income": "receivable", "purchase": "payable", "expense": "payable"}
PARTY_KIND_FOR = {"sale": "customer", "sale_return": "customer", "other_income": "customer",
                  "customer_payment": "customer", "purchase": "supplier", "purchase_return": "supplier",
                  "expense": "supplier", "supplier_payment": "supplier"}
CATEGORY_KIND_FOR = {"expense": "expense", "other_income": "income"}
RETURN_OF = {"sale_return": "sale", "purchase_return": "purchase"}
PAYMENT_DIRECTION = {"customer_payment": "receivable", "supplier_payment": "payable"}
STOCK_SIGN = {"sale": -1, "purchase": 1, "sale_return": 1, "purchase_return": -1}


def err(status: int, code: str, ar: str, en: str, details: object = None) -> AppError:
    return AppError(status, code, ar, en, details)


TXN_NOT_FOUND = err(404, "transaction_not_found", "المعاملة غير موجودة", "Transaction not found")


def today_muscat() -> date:
    return (datetime.now(UTC) + MUSCAT).date()


def request_fingerprint(data: TxnIn) -> str:
    payload = data.model_dump(mode="json", exclude={"idempotency_key", "allow_duplicate"})
    return hashlib.sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


@dataclass
class _Line:
    product: Product | None
    description: str
    quantity: Decimal
    unit_price: int
    total: int
    unit_cost: int


@dataclass
class _Plan:
    lines: list[_Line] = field(default_factory=list)
    subtotal: int = 0
    discount: int = 0
    total: int = 0
    paid: int = 0
    cost: int = 0
    party: Party | None = None
    category: Category | None = None
    related: Transaction | None = None


# ============================================================================================ create
async def create_transaction(ctx: Ctx, data: TxnIn, *, source: str = "manual",
                             supersedes_id: uuid.UUID | None = None, commit: bool = True) -> tuple[Transaction, bool]:
    """Validate, post and persist a confirmed transaction. Returns (transaction, replayed)."""
    db, bid = ctx.db, ctx.business_id
    fingerprint = request_fingerprint(data)
    existing = (await db.execute(select(Transaction).where(
        Transaction.business_id == bid, Transaction.idempotency_key == data.idempotency_key))).scalar_one_or_none()
    if existing is not None:
        if existing.request_hash != fingerprint:
            raise err(409, "idempotency_conflict", "تم استخدام مفتاح الحفظ نفسه لمعاملة مختلفة",
                      "This idempotency key was already used for a different transaction")
        return existing, True

    if data.txn_date > today_muscat() + timedelta(days=1):
        raise err(422, "future_date", "لا يمكن تسجيل معاملة بتاريخ مستقبلي", "Transaction date cannot be in the future")
    if data.txn_date < date(2000, 1, 1):
        raise err(422, "date_too_old", "التاريخ قديم جداً", "Date is too old")

    plan = await _plan(ctx, data)
    if not data.allow_duplicate:
        await _check_duplicate(ctx, data, plan)

    # Per-business sequence: lock the business row so concurrent inserts get distinct numbers.
    await db.execute(text("SELECT id FROM businesses WHERE id = :b FOR UPDATE"), {"b": bid})
    seq = (await db.execute(select(func.coalesce(func.max(Transaction.seq), 0) + 1)
                            .where(Transaction.business_id == bid))).scalar_one()
    now = datetime.now(UTC)
    txn = Transaction(
        id=uuid.uuid4(), business_id=bid, seq=seq, type=data.type, status="confirmed", txn_date=data.txn_date,
        party_id=plan.party.id if plan.party else None, category_id=plan.category.id if plan.category else None,
        subtotal_baisa=plan.subtotal, discount_baisa=plan.discount, total_baisa=plan.total, paid_now_baisa=plan.paid,
        payment_method="credit" if plan.paid == 0 else data.payment_method,
        transfer_to=data.transfer_to if data.type == "transfer" else None,
        description=data.description, source=source, idempotency_key=data.idempotency_key,
        request_hash=fingerprint, related_id=plan.related.id if plan.related else None,
        supersedes_id=supersedes_id, confirmed_at=now, created_by=ctx.user.id)
    db.add(txn)
    await db.flush()
    for i, ln in enumerate(plan.lines):
        db.add(TransactionItem(business_id=bid, transaction_id=txn.id, position=i,
                               product_id=ln.product.id if ln.product else None, description=ln.description,
                               quantity=ln.quantity, unit_price_baisa=ln.unit_price, line_total_baisa=ln.total,
                               unit_cost_baisa=ln.unit_cost))
    await _apply_stock(plan, data.type, data.restock, +1)

    lines = posting.build_lines(type=data.type, subtotal=plan.subtotal, discount=plan.discount, paid=plan.paid,
                                method=txn.payment_method, cost=plan.cost, party_id=txn.party_id,
                                transfer_to=data.transfer_to, restock=data.restock)
    await _write_entry(ctx, txn, "original", lines)

    outstanding = plan.total - plan.paid
    if data.type in CREDIT_TYPES and outstanding > 0:
        db.add(OpenItem(business_id=bid, transaction_id=txn.id, party_id=txn.party_id,
                        direction=CREDIT_TYPES[data.type], original_baisa=outstanding,
                        outstanding_baisa=outstanding, status="open", due_date=data.due_date))
    if data.type in PAYMENT_DIRECTION:
        await _allocate_payment(ctx, txn, data)
    if data.type in RETURN_OF and outstanding > 0:
        await _credit_related(ctx, txn, plan.related, outstanding)

    await audit(db, "transaction.created", request=ctx.request, actor_user_id=ctx.user.id, business_id=bid,
                target_type="transaction", target_id=str(txn.id),
                meta={"seq": seq, "type": data.type, "total_baisa": plan.total, "paid_baisa": plan.paid,
                      "source": source, "supersedes": str(supersedes_id) if supersedes_id else None})
    if commit:
        try:
            await db.commit()
        except IntegrityError as e:
            await db.rollback()
            if "uq_transactions_business_idem" in str(e.orig):
                again = (await db.execute(select(Transaction).where(
                    Transaction.business_id == bid, Transaction.idempotency_key == data.idempotency_key))).scalar_one()
                return again, True
            raise
    return txn, False


async def _plan(ctx: Ctx, data: TxnIn) -> _Plan:
    db, bid, t = ctx.db, ctx.business_id, data.type
    plan = _Plan()

    # ---- party
    if data.party_id:
        plan.party = (await db.execute(select(Party).where(Party.business_id == bid, Party.id == data.party_id))
                      ).scalar_one_or_none()
        if plan.party is None:
            raise err(404, "party_not_found", "العميل/المورد غير موجود", "Customer/supplier not found")
    elif data.party_name:
        kind = PARTY_KIND_FOR.get(t, "customer")
        norm = normalize_name(data.party_name)
        plan.party = (await db.execute(select(Party).where(
            Party.business_id == bid, Party.name_normalized == norm, Party.archived_at.is_(None)))).scalars().first()
        if plan.party is None:
            plan.party = Party(business_id=bid, kind=kind, name=data.party_name, name_normalized=norm)
            db.add(plan.party)
            await db.flush()
    if plan.party is not None and t in PARTY_KIND_FOR:
        need = PARTY_KIND_FOR[t]
        if plan.party.kind not in (need, "both"):
            plan.party.kind = "both"  # a customer can also become a supplier

    # ---- category
    if data.category_id:
        if t not in CATEGORY_KIND_FOR:
            raise err(422, "category_not_allowed", "التصنيف غير متاح لهذا النوع", "Category not allowed for this type")
        plan.category = (await db.execute(select(Category).where(
            Category.business_id == bid, Category.id == data.category_id))).scalar_one_or_none()
        if plan.category is None or plan.category.kind != CATEGORY_KIND_FOR[t]:
            raise err(404, "category_not_found", "التصنيف غير موجود", "Category not found")

    # ---- lines
    if data.items:
        if t not in ITEM_TYPES:
            raise err(422, "items_not_allowed", "هذا النوع لا يقبل أصنافاً؛ أدخل المبلغ", "Use an amount for this type")
        pids = {i.product_id for i in data.items if i.product_id}
        products = {}
        if pids:
            products = {p.id: p for p in (await db.execute(select(Product).where(
                Product.business_id == bid, Product.id.in_(pids)))).scalars()}
        for it in data.items:
            p = products.get(it.product_id) if it.product_id else None
            if it.product_id and p is None:
                raise err(404, "product_not_found", "المنتج غير موجود", "Product not found")
            if p is not None and p.archived_at is not None:
                raise err(422, "product_archived", f"المنتج «{p.name}» مؤرشف", f"Product '{p.name}' is archived")
            qty = Decimal(it.quantity)
            if it.unit_price is not None:
                unit = parse_omr(it.unit_price)
            elif p is not None:
                unit = p.unit_cost_baisa if t in ("purchase", "purchase_return") else p.price_baisa
            else:
                raise err(422, "price_required", "أدخل سعر الوحدة", "Unit price is required")
            desc = it.description or (p.name if p else "")
            if not desc:
                raise err(422, "description_required", "أدخل وصف البند أو اختر منتجاً", "Describe the line or pick a product")
            unit_cost = p.unit_cost_baisa if (p is not None and t in ("sale", "sale_return")) else 0
            plan.lines.append(_Line(p, desc, qty, unit, line_total(unit, qty), unit_cost))
        plan.subtotal = sum(ln.total for ln in plan.lines)
        plan.cost = sum(line_total(ln.unit_cost, ln.quantity) for ln in plan.lines)
    else:
        if data.amount is None:
            raise err(422, "amount_required", "أدخل المبلغ أو أضف أصنافاً", "Enter an amount or add items")
        plan.subtotal = parse_omr(data.amount)
        if t in ITEM_TYPES:
            plan.lines.append(_Line(None, data.description or t, Decimal(1), plan.subtotal, plan.subtotal, 0))

    plan.discount = parse_omr(data.discount or "0")
    if plan.discount and t not in ("sale", "purchase", "expense", "other_income"):
        raise err(422, "discount_not_allowed", "الخصم غير متاح لهذا النوع", "Discount not allowed for this type")
    if plan.discount > plan.subtotal:
        raise err(422, "discount_too_large", "الخصم أكبر من المبلغ", "Discount exceeds the subtotal")
    plan.total = plan.subtotal - plan.discount
    if plan.total <= 0:
        raise err(422, "total_not_positive", "المبلغ الإجمالي يجب أن يكون أكبر من صفر", "Total must be greater than zero")

    # ---- paid now
    if data.payment_method == "credit":
        if t not in CREDIT_TYPES and t not in RETURN_OF:
            raise err(422, "credit_not_allowed", "هذا النوع لا يكون بالآجل", "This type cannot be on credit")
        plan.paid = 0 if data.paid is None else parse_omr(data.paid)
        if plan.paid != 0:
            raise err(422, "credit_paid_mismatch", "البيع بالآجل يعني أن المدفوع الآن صفر؛ اختر طريقة الدفع للمبلغ المدفوع",
                      "Credit means nothing paid now; choose cash/bank for the paid part")
    else:
        plan.paid = plan.total if data.paid is None else parse_omr(data.paid)
        if plan.paid > plan.total:
            raise err(422, "paid_exceeds_total", "المدفوع أكبر من الإجمالي", "Paid amount exceeds the total")
        if plan.paid < plan.total and t not in CREDIT_TYPES and t not in RETURN_OF:
            raise err(422, "must_be_fully_paid", "هذا النوع يجب أن يُدفع كاملاً", "This type must be fully paid")
    outstanding = plan.total - plan.paid
    if t in CREDIT_TYPES and outstanding > 0 and plan.party is None:
        who = "العميل" if CREDIT_TYPES[t] == "receivable" else "المورد"
        raise err(422, "party_required_for_credit", f"حدّد {who} لتسجيل المبلغ المتبقي كدين",
                  "Choose the customer/supplier to record the unpaid balance")
    if t in PAYMENT_DIRECTION and plan.party is None:
        raise err(422, "party_required", "حدّد العميل أو المورد", "Choose the customer or supplier")
    if t == "transfer" and (data.transfer_to is None or data.transfer_to == data.payment_method):
        raise err(422, "transfer_invalid", "اختر حساب التحويل (من النقد إلى البنك أو العكس)",
                  "Choose a transfer between cash and bank")

    # ---- returns
    if t in RETURN_OF:
        if data.related_id:
            plan.related = (await db.execute(select(Transaction).where(
                Transaction.business_id == bid, Transaction.id == data.related_id))).scalar_one_or_none()
            if plan.related is None or plan.related.type != RETURN_OF[t] or plan.related.status != "confirmed":
                raise err(422, "related_invalid", "المعاملة الأصلية غير صالحة للإرجاع",
                          "The original transaction is not valid for a return")
            returned = (await db.execute(select(func.coalesce(func.sum(Transaction.total_baisa), 0)).where(
                Transaction.business_id == bid, Transaction.related_id == plan.related.id,
                Transaction.status == "confirmed", Transaction.type == t))).scalar_one()
            if returned + plan.total > plan.related.total_baisa:
                raise err(422, "return_exceeds_original", "قيمة المرتجع أكبر من المتبقي في المعاملة الأصلية",
                          "Return exceeds what remains of the original transaction")
            if plan.party is None and plan.related.party_id:
                plan.party = await db.get(Party, plan.related.party_id)
        if outstanding > 0 and plan.related is None:
            raise err(422, "return_needs_original", "لخصم المرتجع من دين قائم اختر المعاملة الأصلية",
                      "To credit an unpaid balance, select the original transaction")
    return plan


async def _check_duplicate(ctx: Ctx, data: TxnIn, plan: _Plan) -> None:
    since = datetime.now(UTC) - DUPLICATE_WINDOW
    dup = (await ctx.db.execute(select(Transaction.id, Transaction.seq).where(
        Transaction.business_id == ctx.business_id, Transaction.type == data.type,
        Transaction.txn_date == data.txn_date, Transaction.total_baisa == plan.total,
        Transaction.status == "confirmed", Transaction.created_at >= since,
        (Transaction.party_id == plan.party.id) if plan.party else Transaction.party_id.is_(None),
    ).limit(1))).first()
    if dup:
        raise err(409, "possible_duplicate", f"يبدو أنها مكررة للمعاملة رقم {dup.seq} المسجلة قبل قليل",
                  f"This looks like a duplicate of transaction #{dup.seq} recorded moments ago",
                  {"transaction_id": str(dup.id), "seq": dup.seq})


async def _apply_stock(plan: _Plan, type_: str, restock: bool, direction: int) -> None:
    sign = STOCK_SIGN.get(type_)
    if sign is None or (type_ == "sale_return" and not restock):
        return
    for ln in plan.lines:
        p = ln.product
        if p is None or not p.track_inventory:
            continue
        new = (p.stock_qty or Decimal(0)) + sign * direction * ln.quantity
        if new < 0:
            raise err(409, "insufficient_stock", f"الكمية المتوفرة من «{p.name}» هي {p.stock_qty} فقط",
                      f"Only {p.stock_qty} of '{p.name}' in stock",
                      {"product_id": str(p.id), "available": str(p.stock_qty)})
        p.stock_qty = new


async def _write_entry(ctx: Ctx, txn: Transaction, kind: str, lines: list[posting.Line]) -> None:
    accts = await account_ids(ctx.db, ctx.business_id)
    memo = f"#{txn.seq} {txn.type}" + (" (reversal)" if kind == "reversal" else "")
    entry = JournalEntry(id=uuid.uuid4(), business_id=ctx.business_id, transaction_id=txn.id, kind=kind,
                         entry_date=txn.txn_date, memo=memo)
    ctx.db.add(entry)
    await ctx.db.flush()
    for ln in lines:
        ctx.db.add(JournalLine(business_id=ctx.business_id, entry_id=entry.id, account_id=accts[ln.subtype],
                               party_id=ln.party_id, debit_baisa=ln.debit, credit_baisa=ln.credit))
    await ctx.db.flush()


def _set_outstanding(item: OpenItem, value: int) -> None:
    item.outstanding_baisa = value
    item.status = "settled" if value == 0 else ("open" if value == item.original_baisa else "partial")


async def _allocate_payment(ctx: Ctx, txn: Transaction, data: TxnIn) -> None:
    db, bid = ctx.db, ctx.business_id
    direction = PAYMENT_DIRECTION[txn.type]
    q = (select(OpenItem).join(Transaction, Transaction.id == OpenItem.transaction_id)
         .where(OpenItem.business_id == bid, OpenItem.party_id == txn.party_id, OpenItem.direction == direction,
                OpenItem.status.in_(("open", "partial")))
         .order_by(Transaction.txn_date, Transaction.seq).with_for_update(of=OpenItem))
    items = list((await db.execute(q)).scalars())
    total_open = sum(i.outstanding_baisa for i in items)
    if txn.total_baisa > total_open:
        raise err(422, "payment_exceeds_balance",
                  "المبلغ أكبر من الرصيد المستحق", "Payment exceeds the outstanding balance",
                  {"outstanding_baisa": total_open})
    plan: list[tuple[OpenItem, int]] = []
    if data.allocations:
        by_id = {i.id: i for i in items}
        for a in data.allocations:
            item = by_id.get(a.open_item_id)
            amt = parse_omr(a.amount)
            if item is None:
                raise err(404, "open_item_not_found", "الدين المحدد غير موجود", "Open item not found")
            if amt > item.outstanding_baisa:
                raise err(422, "allocation_exceeds_item", "المبلغ المخصص أكبر من المتبقي", "Allocation exceeds the balance")
            plan.append((item, amt))
        if sum(a for _, a in plan) != txn.total_baisa:
            raise err(422, "allocation_mismatch", "مجموع التخصيص يجب أن يساوي مبلغ الدفعة",
                      "Allocations must add up to the payment amount")
    else:  # oldest first
        left = txn.total_baisa
        for item in items:
            if left == 0:
                break
            amt = min(left, item.outstanding_baisa)
            plan.append((item, amt))
            left -= amt
    db.add(Payment(business_id=bid, transaction_id=txn.id, party_id=txn.party_id, direction=direction,
                   amount_baisa=txn.total_baisa, method=txn.payment_method))
    for item, amt in plan:
        if amt <= 0:
            continue
        _set_outstanding(item, item.outstanding_baisa - amt)
        db.add(PaymentAllocation(business_id=bid, open_item_id=item.id, source_transaction_id=txn.id, amount_baisa=amt))
    await db.flush()


async def _credit_related(ctx: Ctx, txn: Transaction, related: Transaction | None, amount: int) -> None:
    """Unrefunded part of a return reduces what the customer (or we) still owe on the original document."""
    assert related is not None
    item = (await ctx.db.execute(select(OpenItem).where(
        OpenItem.business_id == ctx.business_id, OpenItem.transaction_id == related.id).with_for_update())
            ).scalar_one_or_none()
    if item is None or item.outstanding_baisa < amount:
        raise err(422, "return_credit_exceeds_balance",
                  "الجزء غير المسترد أكبر من المبلغ المتبقي على المعاملة الأصلية؛ سجّل المبلغ المسترد نقداً",
                  "The unrefunded part exceeds the open balance of the original; record it as refunded")
    _set_outstanding(item, item.outstanding_baisa - amount)
    ctx.db.add(PaymentAllocation(business_id=ctx.business_id, open_item_id=item.id, source_transaction_id=txn.id,
                                 amount_baisa=amount))
    await ctx.db.flush()


# ============================================================================================ void / correct
async def void_transaction(ctx: Ctx, txn_id: uuid.UUID, reason: str, *, commit: bool = True,
                           action: str = "transaction.voided") -> Transaction:
    db, bid = ctx.db, ctx.business_id
    txn = (await db.execute(select(Transaction).where(Transaction.business_id == bid, Transaction.id == txn_id)
                            .with_for_update())).scalar_one_or_none()
    if txn is None:
        raise TXN_NOT_FOUND
    if txn.status == "voided":
        raise err(409, "already_voided", "المعاملة ملغاة مسبقاً", "Transaction is already voided")

    item = (await db.execute(select(OpenItem).where(OpenItem.business_id == bid, OpenItem.transaction_id == txn.id)
                             .with_for_update())).scalar_one_or_none()
    if item is not None:
        settled_by = (await db.execute(select(func.count()).select_from(PaymentAllocation).where(
            PaymentAllocation.business_id == bid, PaymentAllocation.open_item_id == item.id,
            PaymentAllocation.reversed_at.is_(None)))).scalar_one()
        if settled_by:
            raise err(409, "has_payments", "توجد دفعات أو مرتجعات مسجلة على هذه المعاملة؛ ألغِها أولاً",
                      "Payments or returns are applied to this transaction; void them first")
    active_returns = (await db.execute(select(func.count()).select_from(Transaction).where(
        Transaction.business_id == bid, Transaction.related_id == txn.id, Transaction.status == "confirmed"))).scalar_one()
    if active_returns:
        raise err(409, "has_returns", "توجد مرتجعات مرتبطة بهذه المعاملة؛ ألغِها أولاً",
                  "Returns reference this transaction; void them first")

    # Undo allocations this transaction made (payment or return credit)
    allocs = list((await db.execute(select(PaymentAllocation).where(
        PaymentAllocation.business_id == bid, PaymentAllocation.source_transaction_id == txn.id,
        PaymentAllocation.reversed_at.is_(None)))).scalars())
    now = datetime.now(UTC)
    for a in allocs:
        oi = (await db.execute(select(OpenItem).where(OpenItem.id == a.open_item_id).with_for_update())).scalar_one()
        _set_outstanding(oi, oi.outstanding_baisa + a.amount_baisa)
        a.reversed_at = now
    if item is not None:
        item.outstanding_baisa, item.status = 0, "cancelled"

    # Undo stock movements
    rows = (await db.execute(select(TransactionItem, Product).outerjoin(
        Product, and_(Product.business_id == TransactionItem.business_id, Product.id == TransactionItem.product_id))
        .where(TransactionItem.business_id == bid, TransactionItem.transaction_id == txn.id))).all()
    restocked = await _was_restocked(ctx, txn)
    plan = _Plan(lines=[_Line(p, ti.description, ti.quantity, ti.unit_price_baisa, ti.line_total_baisa,
                              ti.unit_cost_baisa) for ti, p in rows])
    await _apply_stock(plan, txn.type, restocked, -1)

    # Reversal journal entry (dated like the original so period reports stay consistent)
    orig = (await db.execute(select(JournalLine, Account.subtype).join(Account, Account.id == JournalLine.account_id)
                             .join(JournalEntry, ENTRY_ON)
                             .where(JournalEntry.business_id == bid, JournalEntry.transaction_id == txn.id,
                                    JournalEntry.kind == "original"))).all()
    lines = [posting.Line(sub, debit=jl.debit_baisa, credit=jl.credit_baisa, party_id=jl.party_id) for jl, sub in orig]
    await _write_entry(ctx, txn, "reversal", posting.reverse(lines))

    txn.status, txn.voided_at, txn.voided_by, txn.void_reason = "voided", now, ctx.user.id, reason
    txn.updated_at = now
    await audit(db, action, request=ctx.request, actor_user_id=ctx.user.id, business_id=bid,
                target_type="transaction", target_id=str(txn.id),
                meta={"seq": txn.seq, "type": txn.type, "total_baisa": txn.total_baisa, "reason": reason})
    await db.flush()
    if commit:
        await db.commit()
    return txn


async def _was_restocked(ctx: Ctx, txn: Transaction) -> bool:
    if txn.type != "sale_return":
        return True
    # restock happened iff the original entry moved inventory
    n = (await ctx.db.execute(select(func.count()).select_from(JournalLine)
                              .join(JournalEntry, ENTRY_ON)
                              .join(Account, Account.id == JournalLine.account_id)
                              .where(JournalEntry.transaction_id == txn.id, JournalEntry.kind == "original",
                                     Account.subtype == "inventory"))).scalar_one()
    return n > 0


async def correct_transaction(ctx: Ctx, txn_id: uuid.UUID, reason: str, replacement: TxnIn) -> Transaction:
    """Correction = void the original (reversal entry) + create the corrected transaction, atomically."""
    original = await void_transaction(ctx, txn_id, f"تصحيح: {reason}", commit=False, action="transaction.corrected")
    new, replayed = await create_transaction(ctx, replacement, source=original.source if original.source != "demo"
                                             else "manual", supersedes_id=original.id, commit=False)
    if replayed:
        raise err(409, "idempotency_conflict", "استخدم مفتاح حفظ جديداً للتصحيح", "Use a new idempotency key")
    await ctx.db.commit()
    return new


async def update_meta(ctx: Ctx, txn_id: uuid.UUID, data: TxnMetaIn) -> Transaction:
    """Non-financial fields only (description, category). Amounts/dates need a correction."""
    db = ctx.db
    txn = (await db.execute(select(Transaction).where(Transaction.business_id == ctx.business_id,
                                                      Transaction.id == txn_id))).scalar_one_or_none()
    if txn is None:
        raise TXN_NOT_FOUND
    before = {"description": txn.description, "category_id": str(txn.category_id) if txn.category_id else None}
    if data.description is not None:
        txn.description = data.description
    if "category_id" in data.model_fields_set:
        if data.category_id is not None:
            kind = CATEGORY_KIND_FOR.get(txn.type)
            cat = (await db.execute(select(Category).where(Category.business_id == ctx.business_id,
                                                          Category.id == data.category_id))).scalar_one_or_none()
            if kind is None or cat is None or cat.kind != kind:
                raise err(422, "category_invalid", "التصنيف غير مناسب لهذه المعاملة",
                          "Category does not fit this transaction")
        txn.category_id = data.category_id
    txn.updated_at = datetime.now(UTC)
    after = {"description": txn.description, "category_id": str(txn.category_id) if txn.category_id else None}
    await audit(db, "transaction.edited", request=ctx.request, actor_user_id=ctx.user.id, business_id=ctx.business_id,
                target_type="transaction", target_id=str(txn.id), meta={"seq": txn.seq, "before": before, "after": after})
    await db.commit()
    return txn


# ============================================================================================ read
@dataclass
class TxnFilters:
    q: str | None = None
    types: list[str] | None = None
    status: str | None = None
    date_from: date | None = None
    date_to: date | None = None
    category_id: uuid.UUID | None = None
    party_id: uuid.UUID | None = None
    product_id: uuid.UUID | None = None
    payment_method: str | None = None
    open_only: bool = False


def _filtered(bid: uuid.UUID, f: TxnFilters) -> Select:
    q = select(Transaction).where(Transaction.business_id == bid)
    if f.types:
        q = q.where(Transaction.type.in_(f.types))
    if f.status:
        q = q.where(Transaction.status == f.status)
    if f.date_from:
        q = q.where(Transaction.txn_date >= f.date_from)
    if f.date_to:
        q = q.where(Transaction.txn_date <= f.date_to)
    if f.category_id:
        q = q.where(Transaction.category_id == f.category_id)
    if f.party_id:
        q = q.where(Transaction.party_id == f.party_id)
    if f.payment_method:
        q = q.where(Transaction.payment_method == f.payment_method)
    if f.product_id:
        q = q.where(exists().where(TransactionItem.transaction_id == Transaction.id,
                                   TransactionItem.product_id == f.product_id))
    if f.open_only:
        q = q.where(exists().where(OpenItem.transaction_id == Transaction.id, OpenItem.status.in_(("open", "partial"))))
    if f.q:
        term = f.q.strip()[:100]
        like, norm = contains_pattern(term), contains_pattern(normalize_name(term))
        conds = [Transaction.description.ilike(like, escape="\\"),
                 exists().where(Party.id == Transaction.party_id, Party.name_normalized.like(norm, escape="\\")),
                 exists().where(TransactionItem.transaction_id == Transaction.id,
                                TransactionItem.description.ilike(like, escape="\\"))]
        digits = term.lstrip("#")
        if digits.isdigit():
            conds.append(cast(Transaction.seq, String) == digits)
        q = q.where(or_(*conds))
    return q


async def list_transactions(ctx: Ctx, f: TxnFilters, limit: int, offset: int) -> TxnPage:
    base = _filtered(ctx.business_id, f)
    sub = base.subquery()
    total, sum_total = (await ctx.db.execute(
        select(func.count(), func.coalesce(func.sum(sub.c.total_baisa).filter(sub.c.status == "confirmed"), 0))
        .select_from(sub))).one()
    rows = list((await ctx.db.execute(base.order_by(Transaction.txn_date.desc(), Transaction.seq.desc())
                                       .limit(limit).offset(offset))).scalars())
    return TxnPage(items=await to_out(ctx, rows), total=total, limit=limit, offset=offset, sum_total_baisa=sum_total)


async def iter_all(ctx: Ctx, f: TxnFilters, cap: int = 20000) -> list[TxnOut]:
    rows = list((await ctx.db.execute(_filtered(ctx.business_id, f)
                                       .order_by(Transaction.txn_date, Transaction.seq).limit(cap))).scalars())
    return await to_out(ctx, rows)


async def to_out(ctx: Ctx, rows: list[Transaction]) -> list[TxnOut]:
    if not rows:
        return []
    db, ids = ctx.db, [t.id for t in rows]
    parties = {p.id: p.name for p in (await db.execute(select(Party).where(
        Party.id.in_({t.party_id for t in rows if t.party_id})))).scalars()} if any(t.party_id for t in rows) else {}
    cats = {c.id: c for c in (await db.execute(select(Category).where(
        Category.id.in_({t.category_id for t in rows if t.category_id})))).scalars()} if any(
        t.category_id for t in rows) else {}
    first_items: dict[uuid.UUID, tuple] = {}
    counts: dict[uuid.UUID, int] = {}
    for ti, pname in (await db.execute(select(TransactionItem, Product.name).outerjoin(
            Product, Product.id == TransactionItem.product_id).where(TransactionItem.transaction_id.in_(ids))
            .order_by(TransactionItem.position))).all():
        counts[ti.transaction_id] = counts.get(ti.transaction_id, 0) + 1
        first_items.setdefault(ti.transaction_id, (pname or ti.description, ti.quantity, ti.unit_price_baisa))
    open_items = {o.transaction_id: o for o in (await db.execute(select(OpenItem).where(
        OpenItem.transaction_id.in_(ids)))).scalars()}
    superseded = dict((await db.execute(select(Transaction.supersedes_id, Transaction.id).where(
        Transaction.business_id == ctx.business_id, Transaction.supersedes_id.in_(ids)))).all())
    out = []
    for t in rows:
        oi = open_items.get(t.id)
        outstanding = oi.outstanding_baisa if (oi and t.status == "confirmed") else 0
        fi = first_items.get(t.id)
        cat = cats.get(t.category_id) if t.category_id else None
        out.append(TxnOut(
            id=t.id, business_id=t.business_id, seq=t.seq, type=t.type, status=t.status, txn_date=t.txn_date,
            party_id=t.party_id, party_name=parties.get(t.party_id) if t.party_id else None,
            category_id=t.category_id, category_name_ar=cat.name_ar if cat else None,
            category_name_en=cat.name_en if cat else None,
            product_name=fi[0] if fi else None, quantity=fi[1] if fi else None, unit_price_baisa=fi[2] if fi else None,
            items_count=counts.get(t.id, 0), subtotal_baisa=t.subtotal_baisa, discount_baisa=t.discount_baisa,
            total_baisa=t.total_baisa, paid_now_baisa=t.paid_now_baisa,
            paid_total_baisa=t.total_baisa - outstanding if t.type in CREDIT_TYPES else t.paid_now_baisa,
            outstanding_baisa=outstanding, payment_method=t.payment_method, transfer_to=t.transfer_to,
            description=t.description, source=t.source, confirmation_status=t.status, confirmed_at=t.confirmed_at,
            related_id=t.related_id, supersedes_id=t.supersedes_id, superseded_by_id=superseded.get(t.id),
            voided_at=t.voided_at, void_reason=t.void_reason, created_at=t.created_at))
    return out


async def get_detail(ctx: Ctx, txn_id: uuid.UUID) -> TxnDetailOut:
    db, bid = ctx.db, ctx.business_id
    txn = (await db.execute(select(Transaction).where(Transaction.business_id == bid, Transaction.id == txn_id))
           ).scalar_one_or_none()
    if txn is None:
        raise TXN_NOT_FOUND
    (base,) = await to_out(ctx, [txn])
    items = [ItemOut(id=ti.id, product_id=ti.product_id, product_name=pname, description=ti.description,
                     quantity=ti.quantity, unit_price_baisa=ti.unit_price_baisa, line_total_baisa=ti.line_total_baisa,
                     unit_cost_baisa=ti.unit_cost_baisa)
             for ti, pname in (await db.execute(select(TransactionItem, Product.name).outerjoin(
                 Product, Product.id == TransactionItem.product_id).where(TransactionItem.transaction_id == txn.id)
                 .order_by(TransactionItem.position))).all()]
    journal = [JournalLineOut(entry_kind=kind, account_code=a.code, account_name_ar=a.name_ar, account_name_en=a.name_en,
                              debit_baisa=jl.debit_baisa, credit_baisa=jl.credit_baisa)
               for jl, a, kind in (await db.execute(
                   select(JournalLine, Account, JournalEntry.kind).join(Account, Account.id == JournalLine.account_id)
                   .join(JournalEntry, ENTRY_ON)
                   .where(JournalEntry.transaction_id == txn.id).order_by(JournalEntry.created_at, Account.code))).all()]
    oi = (await db.execute(select(OpenItem).where(OpenItem.transaction_id == txn.id))).scalar_one_or_none()
    received = await _allocations(ctx, PaymentAllocation.open_item_id == oi.id) if oi else []
    made = await _allocations(ctx, PaymentAllocation.source_transaction_id == txn.id)
    history = [{"action": a.action, "occurred_at": a.occurred_at.isoformat(), "meta": a.meta}
               for a in (await db.execute(select(AuditLog).where(
                   AuditLog.business_id == bid, AuditLog.target_type == "transaction",
                   AuditLog.target_id == str(txn.id)).order_by(AuditLog.occurred_at))).scalars()]
    return TxnDetailOut(**base.model_dump(), items=items, journal=journal, allocations_received=received,
                        allocations_made=made, open_item_id=oi.id if oi else None, due_date=oi.due_date if oi else None,
                        history=history)


async def _allocations(ctx: Ctx, cond) -> list[AllocationOut]:
    src = Transaction.__table__.alias("src")
    target = Transaction.__table__.alias("target")
    rows = (await ctx.db.execute(
        select(PaymentAllocation, OpenItem.transaction_id, target.c.seq, src.c.seq)
        .join(OpenItem, OpenItem.id == PaymentAllocation.open_item_id)
        .join(target, target.c.id == OpenItem.transaction_id)
        .join(src, src.c.id == PaymentAllocation.source_transaction_id)
        .where(PaymentAllocation.business_id == ctx.business_id, cond)
        .order_by(PaymentAllocation.created_at))).all()
    return [AllocationOut(id=a.id, open_item_id=a.open_item_id, open_item_transaction_id=tid,
                          open_item_transaction_seq=tseq, source_transaction_id=a.source_transaction_id,
                          source_transaction_seq=sseq, amount_baisa=a.amount_baisa, created_at=a.created_at,
                          reversed_at=a.reversed_at) for a, tid, tseq, sseq in rows]
