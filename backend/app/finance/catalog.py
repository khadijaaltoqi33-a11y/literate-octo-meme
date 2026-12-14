"""Products, customers/suppliers and categories."""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime
from decimal import Decimal

from sqlalchemy import exists, func, select
from sqlalchemy.exc import IntegrityError

from app.audit.service import audit
from app.core.money import parse_omr
from app.core.text import contains_pattern, normalize_name
from app.finance.calc import pct
from app.finance.deps import Ctx
from app.finance.schemas import (
    CategoryIn,
    CategoryOut,
    OpenItemOut,
    PartyIn,
    PartyOut,
    ProductDetailOut,
    ProductIn,
    ProductOut,
    ProductStats,
)
from app.finance.transactions import err, today_muscat
from app.models import Category, OpenItem, Party, Product, ProductAlias, Transaction, TransactionItem

PRODUCT_NOT_FOUND = err(404, "product_not_found", "المنتج غير موجود", "Product not found")
PARTY_NOT_FOUND = err(404, "party_not_found", "العميل/المورد غير موجود", "Customer/supplier not found")
ALIAS_EXISTS = err(409, "alias_exists", "أحد الأسماء البديلة مستخدم لمنتج آخر",
                   "An alias is used by another product")
DUP_PRODUCT = err(409, "product_exists", "يوجد منتج بنفس الاسم", "A product with this name already exists")


# ============================================================================================ products
async def _aliases(ctx: Ctx, ids: list[uuid.UUID]) -> dict[uuid.UUID, list[str]]:
    out: dict[uuid.UUID, list[str]] = {}
    if ids:
        for a in (await ctx.db.execute(select(ProductAlias).where(
                ProductAlias.business_id == ctx.business_id, ProductAlias.product_id.in_(ids)))).scalars():
            out.setdefault(a.product_id, []).append(a.alias)
    return out


def _product_out(p: Product, aliases: list[str]) -> ProductOut:
    margin = p.price_baisa - p.unit_cost_baisa
    return ProductOut(id=p.id, kind=p.kind, name=p.name, category=p.category, unit=p.unit, description=p.description,
                      price_baisa=p.price_baisa, unit_cost_baisa=p.unit_cost_baisa, unit_margin_baisa=margin,
                      unit_margin_pct=pct(margin, p.price_baisa), track_inventory=p.track_inventory,
                      stock_qty=p.stock_qty, archived=p.archived_at is not None, aliases=aliases, created_at=p.created_at)


async def list_products(ctx: Ctx, q: str | None, category: str | None, include_archived: bool) -> list[ProductOut]:
    stmt = select(Product).where(Product.business_id == ctx.business_id)
    if not include_archived:
        stmt = stmt.where(Product.archived_at.is_(None))
    if category:
        stmt = stmt.where(Product.category == category)
    if q:
        norm = contains_pattern(normalize_name(q))
        stmt = stmt.where(Product.name_normalized.like(norm, escape="\\") | exists().where(
            ProductAlias.product_id == Product.id, ProductAlias.alias_normalized.like(norm, escape="\\")))
    rows = list((await ctx.db.execute(stmt.order_by(Product.archived_at.is_not(None), Product.name))).scalars())
    al = await _aliases(ctx, [p.id for p in rows])
    return [_product_out(p, al.get(p.id, [])) for p in rows]


async def product_categories(ctx: Ctx) -> list[str]:
    return list((await ctx.db.execute(select(Product.category).where(
        Product.business_id == ctx.business_id, Product.category.is_not(None), Product.archived_at.is_(None))
        .distinct().order_by(Product.category))).scalars())


async def _set_aliases(ctx: Ctx, p: Product, aliases: list[str]) -> None:
    await ctx.db.execute(ProductAlias.__table__.delete().where(
        ProductAlias.business_id == ctx.business_id, ProductAlias.product_id == p.id))
    seen = set()
    for a in aliases:
        n = normalize_name(a)
        if n and n not in seen and n != p.name_normalized:
            seen.add(n)
            ctx.db.add(ProductAlias(business_id=ctx.business_id, product_id=p.id, alias=a, alias_normalized=n))


def _validate_stock(data: ProductIn) -> Decimal | None:
    if data.kind == "service" and data.track_inventory:
        raise err(422, "service_no_stock", "الخدمات لا تتبع مخزوناً", "Services do not track inventory")
    if data.track_inventory:
        return Decimal(data.stock_qty or "0")
    return None


async def create_product(ctx: Ctx, data: ProductIn) -> ProductOut:
    p = Product(id=uuid.uuid4(), business_id=ctx.business_id, kind=data.kind, name=data.name,
                name_normalized=normalize_name(data.name), category=data.category, unit=data.unit or "piece",
                description=data.description, price_baisa=parse_omr(data.price),
                unit_cost_baisa=parse_omr(data.unit_cost),
                track_inventory=data.track_inventory, stock_qty=_validate_stock(data), created_by=ctx.user.id)
    ctx.db.add(p)
    try:
        await ctx.db.flush()
        await _set_aliases(ctx, p, data.aliases)
        await audit(ctx.db, "product.created", request=ctx.request, actor_user_id=ctx.user.id,
                    business_id=ctx.business_id, target_type="product", target_id=str(p.id),
                    meta={"name": p.name, "price_baisa": p.price_baisa, "unit_cost_baisa": p.unit_cost_baisa})
        await ctx.db.commit()
    except IntegrityError as e:
        await ctx.db.rollback()
        if "uq_products_business_name" in str(e.orig):
            raise DUP_PRODUCT from None
        if "uq_product_aliases_business_alias" in str(e.orig):
            raise ALIAS_EXISTS from None
        raise
    return (await list_products_by_ids(ctx, [p.id]))[0]


async def list_products_by_ids(ctx: Ctx, ids: list[uuid.UUID]) -> list[ProductOut]:
    rows = list((await ctx.db.execute(select(Product).where(Product.business_id == ctx.business_id,
                                                            Product.id.in_(ids)))).scalars())
    al = await _aliases(ctx, ids)
    return [_product_out(p, al.get(p.id, [])) for p in rows]


async def _get_product(ctx: Ctx, pid: uuid.UUID) -> Product:
    p = (await ctx.db.execute(select(Product).where(Product.business_id == ctx.business_id, Product.id == pid))
         ).scalar_one_or_none()
    if p is None:
        raise PRODUCT_NOT_FOUND
    return p


async def update_product(ctx: Ctx, pid: uuid.UUID, data: ProductIn) -> ProductOut:
    p = await _get_product(ctx, pid)
    before = {"name": p.name, "price_baisa": p.price_baisa, "unit_cost_baisa": p.unit_cost_baisa,
              "stock_qty": str(p.stock_qty) if p.stock_qty is not None else None}
    used = (await ctx.db.execute(select(exists().where(TransactionItem.product_id == p.id)))).scalar()
    if used and data.kind != p.kind:
        raise err(409, "kind_locked", "لا يمكن تغيير النوع لمنتج له معاملات",
                  "Cannot change the kind of a product with sales")
    stock = _validate_stock(data)
    p.kind, p.name, p.name_normalized, p.category = data.kind, data.name, normalize_name(data.name), data.category
    p.unit, p.description = data.unit or "piece", data.description
    p.price_baisa, p.unit_cost_baisa = parse_omr(data.price), parse_omr(data.unit_cost)
    p.track_inventory, p.stock_qty = data.track_inventory, stock
    p.updated_at = datetime.now(UTC)
    try:
        await ctx.db.flush()
        await _set_aliases(ctx, p, data.aliases)
        after = {"name": p.name, "price_baisa": p.price_baisa, "unit_cost_baisa": p.unit_cost_baisa,
                 "stock_qty": str(p.stock_qty) if p.stock_qty is not None else None}
        await audit(ctx.db, "product.updated", request=ctx.request, actor_user_id=ctx.user.id,
                    business_id=ctx.business_id, target_type="product", target_id=str(p.id),
                    meta={"before": before, "after": after})
        await ctx.db.commit()
    except IntegrityError as e:
        await ctx.db.rollback()
        if "uq_products_business_name" in str(e.orig):
            raise DUP_PRODUCT from None
        if "uq_product_aliases_business_alias" in str(e.orig):
            raise ALIAS_EXISTS from None
        raise
    return (await list_products_by_ids(ctx, [p.id]))[0]


async def set_archived(ctx: Ctx, pid: uuid.UUID, archived: bool) -> ProductOut:
    p = await _get_product(ctx, pid)
    p.archived_at = datetime.now(UTC) if archived else None
    try:
        await audit(ctx.db, "product.archived" if archived else "product.restored", request=ctx.request,
                    actor_user_id=ctx.user.id, business_id=ctx.business_id, target_type="product", target_id=str(p.id),
                    meta={"name": p.name})
        await ctx.db.commit()
    except IntegrityError:
        await ctx.db.rollback()
        raise DUP_PRODUCT from None
    return (await list_products_by_ids(ctx, [p.id]))[0]


async def delete_product(ctx: Ctx, pid: uuid.UUID) -> None:
    """Hard delete only if the product never appeared in a transaction; otherwise archive (history preserved)."""
    p = await _get_product(ctx, pid)
    used = (await ctx.db.execute(select(exists().where(TransactionItem.product_id == p.id)))).scalar()
    if used:
        raise err(409, "product_in_use", "للمنتج معاملات مسجلة؛ يمكنك أرشفته بدلاً من حذفه",
                  "This product has transactions; archive it instead")
    await audit(ctx.db, "product.deleted", request=ctx.request, actor_user_id=ctx.user.id, business_id=ctx.business_id,
                target_type="product", target_id=str(p.id), meta={"name": p.name})
    await ctx.db.delete(p)
    await ctx.db.commit()


async def product_detail(ctx: Ctx, pid: uuid.UUID, date_from: date, date_to: date) -> ProductDetailOut:
    from app.finance.reports import product_stats

    p = await _get_product(ctx, pid)
    stats = await product_stats(ctx, date_from, date_to, product_id=p.id)
    st = stats[0] if stats else ProductStats(product_id=p.id, name=p.name, quantity_sold=Decimal(0), revenue_baisa=0,
                                              cost_baisa=0, profit_baisa=0, margin_pct=None, transactions=0)
    rows = (await ctx.db.execute(
        select(Transaction.id, Transaction.seq, Transaction.type, Transaction.txn_date, Transaction.status,
               TransactionItem.quantity, TransactionItem.unit_price_baisa, TransactionItem.line_total_baisa,
               TransactionItem.unit_cost_baisa)
        .join(Transaction, Transaction.id == TransactionItem.transaction_id)
        .where(TransactionItem.business_id == ctx.business_id, TransactionItem.product_id == p.id)
        .order_by(Transaction.txn_date.desc(), Transaction.seq.desc()).limit(200))).all()
    history = [{"transaction_id": str(r[0]), "seq": r[1], "type": r[2], "txn_date": r[3].isoformat(), "status": r[4],
                "quantity": str(r[5]), "unit_price_baisa": r[6], "line_total_baisa": r[7], "unit_cost_baisa": r[8]}
               for r in rows]
    base = _product_out(p, (await _aliases(ctx, [p.id])).get(p.id, []))
    return ProductDetailOut(**base.model_dump(), stats=st, history=history, can_delete=not rows)


# ============================================================================================ parties
async def _balances(ctx: Ctx, ids: list[uuid.UUID]) -> dict[uuid.UUID, tuple[int, int, int]]:
    if not ids:
        return {}
    rows = (await ctx.db.execute(
        select(OpenItem.party_id, OpenItem.direction, func.sum(OpenItem.outstanding_baisa), func.count())
        .where(OpenItem.business_id == ctx.business_id, OpenItem.party_id.in_(ids),
               OpenItem.status.in_(("open", "partial")))
        .group_by(OpenItem.party_id, OpenItem.direction))).all()
    out: dict[uuid.UUID, list[int]] = {}
    for pid, d, amt, n in rows:
        o = out.setdefault(pid, [0, 0, 0])
        o[0 if d == "receivable" else 1] += int(amt)
        o[2] += n
    return {k: (v[0], v[1], v[2]) for k, v in out.items()}


def _party_out(p: Party, bal: tuple[int, int, int] | None) -> PartyOut:
    r, pay, n = bal or (0, 0, 0)
    return PartyOut(id=p.id, kind=p.kind, name=p.name, phone=p.phone, notes=p.notes, archived=p.archived_at is not None,
                    receivable_baisa=r, payable_baisa=pay, open_items=n, created_at=p.created_at)


async def list_parties(ctx: Ctx, kind: str | None, q: str | None, with_balance: bool) -> list[PartyOut]:
    stmt = select(Party).where(Party.business_id == ctx.business_id, Party.archived_at.is_(None))
    if kind in ("customer", "supplier"):
        stmt = stmt.where(Party.kind.in_((kind, "both")))
    if q:
        stmt = stmt.where(Party.name_normalized.like(contains_pattern(normalize_name(q)), escape="\\"))
    rows = list((await ctx.db.execute(stmt.order_by(Party.name))).scalars())
    bal = await _balances(ctx, [p.id for p in rows])
    out = [_party_out(p, bal.get(p.id)) for p in rows]
    if with_balance:
        out = [p for p in out if p.receivable_baisa or p.payable_baisa]
    return out


async def create_party(ctx: Ctx, data: PartyIn) -> PartyOut:
    p = Party(business_id=ctx.business_id, kind=data.kind, name=data.name, name_normalized=normalize_name(data.name),
              phone=data.phone, notes=data.notes)
    ctx.db.add(p)
    await ctx.db.flush()
    await audit(ctx.db, "party.created", request=ctx.request, actor_user_id=ctx.user.id, business_id=ctx.business_id,
                target_type="party", target_id=str(p.id), meta={"kind": p.kind})
    await ctx.db.commit()
    return _party_out(p, None)


async def _get_party(ctx: Ctx, pid: uuid.UUID) -> Party:
    p = (await ctx.db.execute(select(Party).where(Party.business_id == ctx.business_id, Party.id == pid))
         ).scalar_one_or_none()
    if p is None:
        raise PARTY_NOT_FOUND
    return p


async def update_party(ctx: Ctx, pid: uuid.UUID, data: PartyIn) -> PartyOut:
    p = await _get_party(ctx, pid)
    p.kind, p.name, p.name_normalized, p.phone, p.notes = (data.kind, data.name, normalize_name(data.name),
                                                           data.phone, data.notes)
    p.updated_at = datetime.now(UTC)
    await audit(ctx.db, "party.updated", request=ctx.request, actor_user_id=ctx.user.id, business_id=ctx.business_id,
                target_type="party", target_id=str(p.id), meta={"kind": p.kind})
    await ctx.db.commit()
    return _party_out(p, (await _balances(ctx, [p.id])).get(p.id))


async def archive_party(ctx: Ctx, pid: uuid.UUID) -> None:
    p = await _get_party(ctx, pid)
    bal = (await _balances(ctx, [p.id])).get(p.id)
    if bal and (bal[0] or bal[1]):
        raise err(409, "party_has_balance", "لا يمكن أرشفة عميل/مورد عليه رصيد مستحق",
                  "Cannot archive a customer/supplier with an open balance")
    p.archived_at = datetime.now(UTC)
    await audit(ctx.db, "party.archived", request=ctx.request, actor_user_id=ctx.user.id, business_id=ctx.business_id,
                target_type="party", target_id=str(p.id), meta={})
    await ctx.db.commit()


async def get_party(ctx: Ctx, pid: uuid.UUID) -> PartyOut:
    p = await _get_party(ctx, pid)
    return _party_out(p, (await _balances(ctx, [p.id])).get(p.id))


async def open_items(ctx: Ctx, direction: str | None, party_id: uuid.UUID | None) -> list[OpenItemOut]:
    stmt = (select(OpenItem, Transaction.seq, Transaction.type, Transaction.txn_date, Party.name)
            .join(Transaction, Transaction.id == OpenItem.transaction_id).join(Party, Party.id == OpenItem.party_id)
            .where(OpenItem.business_id == ctx.business_id, OpenItem.status.in_(("open", "partial"))))
    if direction:
        stmt = stmt.where(OpenItem.direction == direction)
    if party_id:
        stmt = stmt.where(OpenItem.party_id == party_id)
    today = today_muscat()
    return [OpenItemOut(id=o.id, transaction_id=o.transaction_id, transaction_seq=seq, transaction_type=typ, txn_date=d,
                        due_date=o.due_date, party_id=o.party_id, party_name=name, direction=o.direction,
                        original_baisa=o.original_baisa, outstanding_baisa=o.outstanding_baisa, status=o.status,
                        age_days=(today - d).days)
            for o, seq, typ, d, name in (await ctx.db.execute(stmt.order_by(Transaction.txn_date, Transaction.seq))).all()]


# ============================================================================================ categories
async def list_categories(ctx: Ctx, kind: str | None) -> list[CategoryOut]:
    stmt = select(Category).where(Category.business_id == ctx.business_id, Category.archived_at.is_(None))
    if kind:
        stmt = stmt.where(Category.kind == kind)
    rows = (await ctx.db.execute(stmt.order_by(Category.kind, Category.is_system.desc(), Category.name_ar))).scalars()
    return [CategoryOut(id=c.id, kind=c.kind, key=c.key, name_ar=c.name_ar, name_en=c.name_en, is_system=c.is_system)
            for c in rows]


async def create_category(ctx: Ctx, data: CategoryIn) -> CategoryOut:
    c = Category(business_id=ctx.business_id, kind=data.kind, name_ar=data.name_ar, name_en=data.name_en or data.name_ar)
    ctx.db.add(c)
    try:
        await ctx.db.flush()
        await audit(ctx.db, "category.created", request=ctx.request, actor_user_id=ctx.user.id,
                    business_id=ctx.business_id, target_type="category", target_id=str(c.id), meta={"kind": c.kind})
        await ctx.db.commit()
    except IntegrityError:
        await ctx.db.rollback()
        raise err(409, "category_exists", "التصنيف موجود مسبقاً", "Category already exists") from None
    return CategoryOut(id=c.id, kind=c.kind, key=c.key, name_ar=c.name_ar, name_en=c.name_en, is_system=c.is_system)
