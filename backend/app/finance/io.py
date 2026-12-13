"""CSV / Excel export and CSV import (preview -> explicit confirmation -> commit)."""

from __future__ import annotations

import csv
import hashlib
import io
from datetime import date, datetime
from decimal import Decimal

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from pydantic import ValidationError
from sqlalchemy import select

from app.core.money import MoneyError, format_omr, parse_omr
from app.core.text import normalize_name
from app.finance.deps import Ctx
from app.finance.schemas import TxnIn, TxnOut
from app.finance.transactions import create_transaction, err, today_muscat
from app.models import Category, Product, ProductAlias

TYPE_LABELS = {
    "sale": ("بيع", "Sale"), "purchase": ("شراء", "Purchase"), "expense": ("مصروف", "Expense"),
    "other_income": ("إيراد آخر", "Other income"), "sale_return": ("مرتجع مبيعات (استرداد لعميل)", "Sales refund"),
    "purchase_return": ("مرتجع مشتريات", "Purchase return"), "customer_payment": ("تحصيل من عميل", "Customer payment"),
    "supplier_payment": ("سداد لمورد", "Supplier payment"), "transfer": ("تحويل بين النقد والبنك", "Cash/bank transfer"),
    "owner_contribution": ("إيداع من المالك", "Owner contribution"),
    "owner_withdrawal": ("سحب المالك", "Owner withdrawal"),
}
METHOD_LABELS = {"cash": ("نقداً", "Cash"), "bank_transfer": ("تحويل بنكي", "Bank transfer"), "credit": ("آجل", "Credit")}
STATUS_LABELS = {"confirmed": ("مؤكدة", "Confirmed"), "voided": ("ملغاة", "Voided")}
SOURCE_LABELS = {"manual": ("يدوي", "Manual"), "import": ("استيراد", "Import"), "demo": ("تجريبي", "Demo"),
                 "agent_text": ("المساعد (نص)", "Assistant (text)"), "agent_voice": ("المساعد (صوت)", "Assistant (voice)")}

COLUMNS = [("seq", "رقم", "No."), ("txn_date", "التاريخ", "Date"), ("type", "النوع", "Type"),
           ("status", "الحالة", "Status"), ("party", "العميل/المورد", "Customer/Supplier"),
           ("category", "التصنيف", "Category"), ("product", "المنتج/البند", "Product/Item"),
           ("quantity", "الكمية", "Quantity"), ("unit_price", "سعر الوحدة", "Unit price"),
           ("subtotal", "المجموع قبل الخصم", "Subtotal"), ("discount", "الخصم", "Discount"),
           ("total", "الإجمالي", "Total"), ("paid", "المدفوع", "Paid"), ("outstanding", "المتبقي", "Outstanding"),
           ("method", "طريقة الدفع", "Payment method"), ("description", "الوصف", "Description"),
           ("source", "مصدر التسجيل", "Source"), ("confirmed_at", "وقت التأكيد", "Confirmed at")]
MONEY_COLS = {"unit_price", "subtotal", "discount", "total", "paid", "outstanding"}


def _safe(value: str) -> str:
    """Neutralise spreadsheet formula injection in text cells."""
    return "'" + value if value and value[0] in "=+-@\t\r" else value


def _row(t: TxnOut, lang: str) -> dict:
    i = 0 if lang == "ar" else 1
    return {
        "seq": t.seq, "txn_date": t.txn_date.isoformat(), "type": TYPE_LABELS[t.type][i],
        "status": STATUS_LABELS[t.status][i], "party": _safe(t.party_name or ""),
        "category": _safe((t.category_name_ar if i == 0 else t.category_name_en) or ""),
        "product": _safe((t.product_name or "") + (f" (+{t.items_count - 1})" if t.items_count > 1 else "")),
        "quantity": str(t.quantity) if t.quantity is not None else "",
        "unit_price": t.unit_price_baisa, "subtotal": t.subtotal_baisa, "discount": t.discount_baisa,
        "total": t.total_baisa, "paid": t.paid_total_baisa, "outstanding": t.outstanding_baisa,
        "method": METHOD_LABELS[t.payment_method][i], "description": _safe(t.description),
        "source": SOURCE_LABELS.get(t.source, (t.source, t.source))[i],
        "confirmed_at": t.confirmed_at.strftime("%Y-%m-%d %H:%M"),
    }


def to_csv(rows: list[TxnOut], lang: str) -> bytes:
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow([c[1] if lang == "ar" else c[2] for c in COLUMNS])
    for t in rows:
        r = _row(t, lang)
        w.writerow([format_omr(r[k]) if k in MONEY_COLS and r[k] != "" and r[k] is not None else r[k]
                    for k, _, _ in COLUMNS])
    return ("﻿" + buf.getvalue()).encode("utf-8")  # BOM so Excel opens Arabic correctly


def to_xlsx(rows: list[TxnOut], lang: str, business_name: str, is_demo: bool, period: str) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "المعاملات" if lang == "ar" else "Transactions"
    ws.sheet_view.rightToLeft = lang == "ar"
    title = f"{business_name} — {period}" + ((" — بيانات تجريبية" if lang == "ar" else " — DEMO DATA") if is_demo else "")
    ws.append([title])
    ws["A1"].font = Font(bold=True, size=13)
    ws.append([c[1] if lang == "ar" else c[2] for c in COLUMNS])
    for cell in ws[2]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="124C40")
        cell.alignment = Alignment(horizontal="center")
    for t in rows:
        r = _row(t, lang)
        ws.append([Decimal(r[k]) / 1000 if k in MONEY_COLS and r[k] is not None and r[k] != "" else r[k]
                   for k, _, _ in COLUMNS])
    money_idx = [i + 1 for i, (k, _, _) in enumerate(COLUMNS) if k in MONEY_COLS]
    for row in ws.iter_rows(min_row=3):
        for idx in money_idx:
            row[idx - 1].number_format = "#,##0.000"
    widths = {"description": 36, "party": 22, "product": 26, "type": 20, "category": 18, "confirmed_at": 18}
    for i, (k, _, _) in enumerate(COLUMNS):
        ws.column_dimensions[ws.cell(row=2, column=i + 1).column_letter].width = widths.get(k, 13)
    ws.freeze_panes = "A3"
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


# ============================================================================================ import
IMPORT_TYPES = {"sale", "purchase", "expense", "other_income", "owner_contribution", "owner_withdrawal"}
HEADER_ALIASES = {
    "date": "date", "التاريخ": "date", "type": "type", "النوع": "type", "description": "description", "الوصف": "description",
    "product": "product", "المنتج": "product", "quantity": "quantity", "الكمية": "quantity",
    "unit_price": "unit_price", "سعر الوحدة": "unit_price", "amount": "amount", "المبلغ": "amount",
    "discount": "discount", "الخصم": "discount", "paid": "paid", "المدفوع": "paid",
    "payment_method": "payment_method", "طريقة الدفع": "payment_method", "party": "party",
    "العميل/المورد": "party", "category": "category", "التصنيف": "category",
}
TYPE_WORDS = {normalize_name(w): k for k, (ar, en) in TYPE_LABELS.items() for w in (k, ar, en)} | {
    normalize_name("مبيعات"): "sale", normalize_name("مشتريات"): "purchase", normalize_name("مصاريف"): "expense"}
METHOD_WORDS = {normalize_name(w): k for k, (ar, en) in METHOD_LABELS.items() for w in (k, ar, en)} | {
    "bank": "bank_transfer", normalize_name("بنك"): "bank_transfer", normalize_name("نقد"): "cash",
    normalize_name("كاش"): "cash", normalize_name("دين"): "credit"}
TEMPLATE = ("date,type,description,product,quantity,unit_price,amount,discount,paid,payment_method,party,category\n"
            "2026-12-01,sale,بيع علب حلوى,حلوى عمانية,3,4.500,,0,,cash,,\n"
            "2026-12-02,sale,طلب مناسبة,,,,25.000,,10.000,cash,أم أحمد,\n"
            "2026-12-03,expense,فاتورة الكهرباء,,,,18.750,,,bank_transfer,,كهرباء وماء\n")
MAX_ROWS = 2000


def _parse_date(s: str) -> date:
    s = s.strip().translate(str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789"))
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%Y/%m/%d"):
        try:
            return datetime.strptime(s, fmt).date()  # noqa: DTZ007 - a calendar date, no time zone involved
        except ValueError:
            continue
    raise ValueError("invalid date")


async def preview_import(ctx: Ctx, raw: bytes) -> dict:
    if len(raw) > 1_000_000:
        raise err(413, "file_too_large", "الملف أكبر من 1 ميجابايت", "File is larger than 1 MB")
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise err(422, "bad_encoding", "احفظ الملف بترميز UTF-8", "Save the file as UTF-8") from None
    reader = csv.reader(io.StringIO(text))
    try:
        header = [HEADER_ALIASES.get(h.strip().lower(), HEADER_ALIASES.get(h.strip(), "")) for h in next(reader)]
    except StopIteration:
        raise err(422, "empty_file", "الملف فارغ", "The file is empty") from None
    if "date" not in header or "type" not in header:
        raise err(422, "missing_columns", "الملف يحتاج عمودي date و type على الأقل", "The file needs date and type columns")

    products: dict[str, str] = {}
    for p in (await ctx.db.execute(select(Product).where(Product.business_id == ctx.business_id,
                                                         Product.archived_at.is_(None)))).scalars():
        products[p.name_normalized] = str(p.id)
    for a in (await ctx.db.execute(select(ProductAlias).where(ProductAlias.business_id == ctx.business_id))).scalars():
        products.setdefault(a.alias_normalized, str(a.product_id))
    cats: dict[tuple[str, str], str] = {}
    for c in (await ctx.db.execute(select(Category).where(Category.business_id == ctx.business_id,
                                                          Category.archived_at.is_(None)))).scalars():
        cats[(c.kind, normalize_name(c.name_ar))] = str(c.id)
        cats[(c.kind, normalize_name(c.name_en))] = str(c.id)

    rows, seen = [], {}
    for n, values in enumerate(reader, start=2):
        if not any(v.strip() for v in values):
            continue
        if len(rows) >= MAX_ROWS:
            raise err(422, "too_many_rows", f"الحد الأقصى {MAX_ROWS} صف", f"Maximum {MAX_ROWS} rows")
        r = {header[i]: v.strip() for i, v in enumerate(values) if i < len(header) and header[i]}
        errors: list[str] = []
        payload: dict = {}
        try:
            d = _parse_date(r.get("date", ""))
            if d > today_muscat():
                errors.append("future_date")
            typ = TYPE_WORDS.get(normalize_name(r.get("type", "")))
            if typ not in IMPORT_TYPES:
                errors.append("unsupported_type")
            method = METHOD_WORDS.get(normalize_name(r.get("payment_method", "") or "cash"))
            if method is None:
                errors.append("invalid_payment_method")
            payload = {"type": typ, "txn_date": d.isoformat(), "description": r.get("description", "")[:500],
                       "payment_method": method or "cash", "discount": r.get("discount") or "0"}
            if r.get("paid"):
                payload["paid"] = r["paid"]
            if r.get("party"):
                payload["party_name"] = r["party"][:120]
            if r.get("category") and typ in ("expense", "other_income"):
                cid = cats.get(("expense" if typ == "expense" else "income", normalize_name(r["category"])))
                if cid:
                    payload["category_id"] = cid
                else:
                    errors.append("unknown_category")
            if typ in ("sale", "purchase") and (r.get("product") or r.get("unit_price")):
                item: dict = {"quantity": r.get("quantity") or "1", "description": r.get("product", "")[:200]}
                pid = products.get(normalize_name(r.get("product", "")))
                if pid:
                    item["product_id"] = pid
                if r.get("unit_price"):
                    item["unit_price"] = r["unit_price"]
                elif not pid:
                    errors.append("price_required")
                payload["items"] = [item]
            else:
                if not r.get("amount"):
                    errors.append("amount_required")
                payload["amount"] = r.get("amount") or "0"
            for k in ("amount", "paid", "discount"):
                if payload.get(k):
                    parse_omr(payload[k])
        except (ValueError, MoneyError):
            errors.append("invalid_value")
        canonical = "|".join(f"{k}={r.get(k, '')}" for k in sorted(r))
        seen[canonical] = seen.get(canonical, 0) + 1
        payload["idempotency_key"] = "import-" + hashlib.sha256(
            f"{ctx.business_id}|{canonical}|{seen[canonical]}".encode()).hexdigest()[:40]
        payload["allow_duplicate"] = True
        if not errors:
            try:
                TxnIn.model_validate(payload)
            except ValidationError as e:
                errors.extend(sorted({f"{'.'.join(str(x) for x in er['loc'])}: {er['type']}" for er in e.errors()}))
        rows.append({"row": n, "ok": not errors, "errors": errors, "raw": r, "transaction": payload if not errors else None})
    valid = [r for r in rows if r["ok"]]
    return {"rows": rows, "total_rows": len(rows), "valid_rows": len(valid), "invalid_rows": len(rows) - len(valid)}


async def commit_import(ctx: Ctx, items: list[TxnIn]) -> dict:
    """All-or-nothing: either every row is saved or none is. Re-importing the same file is a no-op
    (idempotency keys are derived from the row content)."""
    created, replayed = [], 0
    for i, data in enumerate(items):
        if data.type not in IMPORT_TYPES:
            raise err(422, "unsupported_type", "نوع غير مدعوم في الاستيراد", "Unsupported type for import", {"index": i})
        try:
            txn, again = await create_transaction(ctx, data, source="import", commit=False)
        except Exception as e:
            await ctx.db.rollback()
            details = {"index": i}
            if hasattr(e, "code"):
                details |= {"code": e.code, "message_ar": e.message_ar, "message_en": e.message_en}
                raise err(422, "import_failed", f"تعذّر حفظ الصف {i + 1}؛ لم يُحفظ أي صف",
                          f"Row {i + 1} failed; nothing was saved", details) from None
            raise
        if again:
            replayed += 1
        else:
            created.append(txn.seq)
    await ctx.db.commit()
    return {"created": len(created), "skipped_already_imported": replayed, "first_seq": min(created) if created else None,
            "last_seq": max(created) if created else None}
