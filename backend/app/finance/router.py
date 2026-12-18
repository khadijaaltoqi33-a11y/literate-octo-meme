"""Financial API. Every route is scoped to /businesses/{business_id}: membership is verified and the database
session is switched to that tenant (RLS) by `business_ctx` before any query runs."""

from __future__ import annotations

import uuid
from datetime import date
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, Depends, File, Query, Response, UploadFile
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy import select

from app.core.money import parse_omr
from app.finance import calc, catalog, io, reports
from app.finance import transactions as svc
from app.finance.deps import Ctx, business_ctx
from app.finance.schemas import (
    CategoryIn,
    CategoryOut,
    CorrectIn,
    OpenItemOut,
    PartyIn,
    PartyOut,
    PricingIn,
    PricingOut,
    ProductDetailOut,
    ProductIn,
    ProductOut,
    TxnCreateOut,
    TxnDetailOut,
    TxnIn,
    TxnMetaIn,
    TxnPage,
    VoidIn,
)
from app.models import Business, BusinessLogo
from app.models.finance import TXN_TYPES
from app.platform.plans import require_feature
from app.reports.pdf import build_pdf

router = APIRouter(prefix="/api/v1/businesses/{business_id}", tags=["finance"])


# ============================================================================================ categories
@router.get("/categories", response_model=list[CategoryOut])
async def list_categories(kind: Literal["expense", "income"] | None = None, ctx: Ctx = Depends(business_ctx)):
    return await catalog.list_categories(ctx, kind)


@router.post("/categories", response_model=CategoryOut, status_code=201)
async def create_category(data: CategoryIn, ctx: Ctx = Depends(business_ctx)):
    return await catalog.create_category(ctx, data)


# ============================================================================================ products
@router.get("/products", response_model=list[ProductOut])
async def list_products(q: str | None = Query(None, max_length=100), category: str | None = None,
                        include_archived: bool = False, ctx: Ctx = Depends(business_ctx)):
    return await catalog.list_products(ctx, q, category, include_archived)


@router.get("/products/categories", response_model=list[str])
async def product_categories(ctx: Ctx = Depends(business_ctx)):
    return await catalog.product_categories(ctx)


@router.post("/products", response_model=ProductOut, status_code=201)
async def create_product(data: ProductIn, ctx: Ctx = Depends(business_ctx)):
    return await catalog.create_product(ctx, data)


@router.get("/products/{product_id}", response_model=ProductDetailOut)
async def product_detail(product_id: uuid.UUID, period: reports.PeriodKey = "all", date_from: date | None = None,
                         date_to: date | None = None, ctx: Ctx = Depends(business_ctx)):
    f, t, _, _ = reports.resolve_period(period, date_from, date_to)
    return await catalog.product_detail(ctx, product_id, f, t)


@router.put("/products/{product_id}", response_model=ProductOut)
async def update_product(product_id: uuid.UUID, data: ProductIn, ctx: Ctx = Depends(business_ctx)):
    return await catalog.update_product(ctx, product_id, data)


@router.post("/products/{product_id}/archive", response_model=ProductOut)
async def archive_product(product_id: uuid.UUID, ctx: Ctx = Depends(business_ctx)):
    return await catalog.set_archived(ctx, product_id, True)


@router.post("/products/{product_id}/restore", response_model=ProductOut)
async def restore_product(product_id: uuid.UUID, ctx: Ctx = Depends(business_ctx)):
    return await catalog.set_archived(ctx, product_id, False)


@router.delete("/products/{product_id}", status_code=204)
async def delete_product(product_id: uuid.UUID, ctx: Ctx = Depends(business_ctx)):
    await catalog.delete_product(ctx, product_id)
    return Response(status_code=204)


# ============================================================================================ parties
@router.get("/parties", response_model=list[PartyOut])
async def list_parties(kind: Literal["customer", "supplier"] | None = None, q: str | None = Query(None, max_length=100),
                       with_balance: bool = False, ctx: Ctx = Depends(business_ctx)):
    return await catalog.list_parties(ctx, kind, q, with_balance)


@router.post("/parties", response_model=PartyOut, status_code=201)
async def create_party(data: PartyIn, ctx: Ctx = Depends(business_ctx)):
    return await catalog.create_party(ctx, data)


@router.get("/parties/{party_id}", response_model=PartyOut)
async def get_party(party_id: uuid.UUID, ctx: Ctx = Depends(business_ctx)):
    return await catalog.get_party(ctx, party_id)


@router.put("/parties/{party_id}", response_model=PartyOut)
async def update_party(party_id: uuid.UUID, data: PartyIn, ctx: Ctx = Depends(business_ctx)):
    return await catalog.update_party(ctx, party_id, data)


@router.post("/parties/{party_id}/archive", status_code=204)
async def archive_party(party_id: uuid.UUID, ctx: Ctx = Depends(business_ctx)):
    await catalog.archive_party(ctx, party_id)
    return Response(status_code=204)


@router.get("/open-items", response_model=list[OpenItemOut])
async def open_items(direction: Literal["receivable", "payable"] | None = None, party_id: uuid.UUID | None = None,
                     ctx: Ctx = Depends(business_ctx)):
    return await catalog.open_items(ctx, direction, party_id)


# ============================================================================================ transactions
def _filters(q: str | None = Query(None, max_length=100), type: str | None = None,  # noqa: A002
             status: Literal["confirmed", "voided"] | None = None, date_from: date | None = None,
             date_to: date | None = None, category_id: uuid.UUID | None = None, party_id: uuid.UUID | None = None,
             product_id: uuid.UUID | None = None,
             payment_method: Literal["cash", "bank_transfer", "credit"] | None = None,
             open_only: bool = False) -> svc.TxnFilters:
    types = [t for t in (type or "").split(",") if t in TXN_TYPES] or None
    return svc.TxnFilters(q=q, types=types, status=status, date_from=date_from, date_to=date_to,
                          category_id=category_id, party_id=party_id, product_id=product_id,
                          payment_method=payment_method, open_only=open_only)


@router.get("/transactions", response_model=TxnPage)
async def list_transactions(f: svc.TxnFilters = Depends(_filters), limit: int = Query(25, ge=1, le=200),
                            offset: int = Query(0, ge=0), ctx: Ctx = Depends(business_ctx)):
    return await svc.list_transactions(ctx, f, limit, offset)


@router.post("/transactions", response_model=TxnCreateOut, status_code=201)
async def create_transaction(data: TxnIn, ctx: Ctx = Depends(business_ctx)):
    """Saves a confirmed transaction. The client sends a fresh `idempotency_key` per form; retries with the same key
    return the original (200, replayed=true) instead of creating a duplicate."""
    txn, replayed = await svc.create_transaction(ctx, data, source="manual")
    body = TxnCreateOut(transaction=await svc.get_detail(ctx, txn.id), replayed=replayed)
    return JSONResponse(body.model_dump(mode="json"), status_code=200 if replayed else 201)


async def _business(ctx: Ctx) -> Business:
    return (await ctx.db.execute(select(Business).where(Business.id == ctx.business_id))).scalar_one()


@router.get("/transactions/export")
async def export_transactions(format: Literal["csv", "xlsx"] = "csv", lang: Literal["ar", "en"] = "ar",  # noqa: A002
                              f: svc.TxnFilters = Depends(_filters), ctx: Ctx = Depends(business_ctx)):
    rows = await svc.iter_all(ctx, f)
    b = await _business(ctx)
    period = f"{f.date_from or '…'} → {f.date_to or '…'}"
    stamp = date.today().isoformat()
    if format == "csv":
        return Response(io.to_csv(rows, lang), media_type="text/csv; charset=utf-8",
                        headers={"content-disposition": f'attachment; filename="dafter-transactions-{stamp}.csv"'})
    return Response(io.to_xlsx(rows, lang, b.name, b.is_demo, period),
                    media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"content-disposition": f'attachment; filename="dafter-transactions-{stamp}.xlsx"'})


@router.get("/transactions/import/template")
async def import_template(ctx: Ctx = Depends(business_ctx)):  # noqa: ARG001 - auth + tenant check
    return Response(("﻿" + io.TEMPLATE).encode(), media_type="text/csv; charset=utf-8",
                    headers={"content-disposition": 'attachment; filename="dafter-import-template.csv"'})


@router.post("/transactions/import/preview")
async def import_preview(file: UploadFile = File(...), ctx: Ctx = Depends(business_ctx)):
    """Parses and validates a CSV. Nothing is saved: the user reviews the rows and confirms with /commit."""
    raw = await file.read(1_000_001)
    return await io.preview_import(ctx, raw)


class ImportCommitIn(BaseModel):
    transactions: list[TxnIn] = Field(min_length=1, max_length=io.MAX_ROWS)
    confirm: Literal[True]


@router.post("/transactions/import/commit")
async def import_commit(data: ImportCommitIn, ctx: Ctx = Depends(business_ctx)):
    return await io.commit_import(ctx, data.transactions)


@router.get("/transactions/{txn_id}", response_model=TxnDetailOut)
async def get_transaction(txn_id: uuid.UUID, ctx: Ctx = Depends(business_ctx)):
    return await svc.get_detail(ctx, txn_id)


@router.patch("/transactions/{txn_id}", response_model=TxnDetailOut)
async def edit_transaction(txn_id: uuid.UUID, data: TxnMetaIn, ctx: Ctx = Depends(business_ctx)):
    """Edits non-financial fields (description, category). Amounts, dates and parties require /correct."""
    await svc.update_meta(ctx, txn_id, data)
    return await svc.get_detail(ctx, txn_id)


@router.post("/transactions/{txn_id}/void", response_model=TxnDetailOut)
async def void_transaction(txn_id: uuid.UUID, data: VoidIn, ctx: Ctx = Depends(business_ctx)):
    await svc.void_transaction(ctx, txn_id, data.reason)
    return await svc.get_detail(ctx, txn_id)


@router.post("/transactions/{txn_id}/correct", response_model=TxnDetailOut, status_code=201)
async def correct_transaction(txn_id: uuid.UUID, data: CorrectIn, ctx: Ctx = Depends(business_ctx)):
    """Voids the original with a reversal entry and records the corrected transaction (linked), atomically."""
    new = await svc.correct_transaction(ctx, txn_id, data.reason, data.replacement)
    return await svc.get_detail(ctx, new.id)


# ============================================================================================ dashboard / reports
@router.get("/dashboard", response_model=reports.DashboardOut)
async def dashboard(period: reports.PeriodKey = "month", date_from: date | None = None, date_to: date | None = None,
                    ctx: Ctx = Depends(business_ctx)):
    return await reports.dashboard(ctx, period, date_from, date_to)


@router.get("/reports/pdf")
async def report_pdf(period: reports.PeriodKey = "month", date_from: date | None = None, date_to: date | None = None,
                     lang: Literal["ar", "en"] = "ar", ctx: Ctx = Depends(require_feature("reports_advanced"))):
    dash = await reports.dashboard(ctx, period, date_from, date_to)
    txns = await svc.iter_all(ctx, svc.TxnFilters(date_from=date.fromisoformat(dash.period["from"]),
                                                  date_to=date.fromisoformat(dash.period["to"])))
    b = await _business(ctx)
    logo = await ctx.db.get(BusinessLogo, ctx.business_id)
    pdf = build_pdf(lang=lang, business_name=b.name, is_demo=b.is_demo, dash=dash, txns=txns,
                    logo=logo.content if logo else None)
    name = f"dafter-report-{dash.period['from']}-{dash.period['to']}.pdf"
    return Response(pdf, media_type="application/pdf", headers={"content-disposition": f'attachment; filename="{name}"'})


@router.get("/ledger/check")
async def ledger_check(ctx: Ctx = Depends(business_ctx)):
    return await reports.ledger_check(ctx)


# ============================================================================================ pricing
def _outcome(o: calc.PriceOutcome) -> dict:
    return {"price_baisa": o.price, "revenue_baisa": o.revenue, "profit_per_unit_baisa": o.profit_per_unit,
            "total_profit_baisa": o.total_profit, "margin_pct": o.margin_pct, "markup_pct": o.markup_pct,
            "break_even_qty": o.break_even_qty, "break_even_reason": o.break_even_reason}


@router.post("/pricing/calculate", response_model=PricingOut)
async def calculate_price(data: PricingIn, ctx: Ctx = Depends(require_feature("smart_pricing"))):  # noqa: ARG001
    """Deterministic pricing assistant (no AI involved; Professional plan). Costs in OMR strings; results in baisa."""
    inp = calc.PricingInput(
        raw_materials=parse_omr(data.raw_materials), packaging=parse_omr(data.packaging), labor=parse_omr(data.labor),
        delivery=parse_omr(data.delivery), operating=parse_omr(data.operating), overhead=parse_omr(data.overhead),
        quantity=Decimal(data.quantity), margin_pct=Decimal(data.margin_pct),
        price=parse_omr(data.price) if data.price else None, rounding_step=parse_omr(data.rounding_step))
    r = calc.pricing(inp)
    return PricingOut(
        total_cost_baisa=r.total_cost, variable_cost_baisa=r.variable_cost, fixed_cost_baisa=r.fixed_cost,
        cost_per_unit_baisa=r.cost_per_unit, variable_cost_per_unit_baisa=r.variable_cost_per_unit,
        break_even_price_baisa=r.break_even_price, quantity=inp.quantity, margin_pct=inp.margin_pct,
        suggested=_outcome(r.suggested), simulated=_outcome(r.simulated) if r.simulated else None,
        scenarios=[{"margin_pct": str(m), **_outcome(o)} for m, o in r.scenarios])
