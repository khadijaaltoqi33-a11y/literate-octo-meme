"""Financial summary PDF (server-side, ReportLab). Arabic is shaped with arabic-reshaper + python-bidi and set in
IBM Plex Sans Arabic (SIL OFL, bundled in ./fonts). All figures come from app.finance.reports (database)."""

from __future__ import annotations

import io
from datetime import UTC, datetime
from pathlib import Path
from xml.sax.saxutils import escape

import arabic_reshaper
from bidi.algorithm import get_display
from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT, TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Image, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from app.core.money import format_omr
from app.finance.io import METHOD_LABELS, TYPE_LABELS
from app.finance.reports import DashboardOut
from app.finance.schemas import TxnOut

FONT_DIR = Path(__file__).parent / "fonts"
_registered = False
GREEN, MINT, GOLD, INK = (colors.HexColor(c) for c in ("#124C40", "#E8F5EF", "#C7A66B", "#182522"))


def _fonts() -> None:
    global _registered
    if not _registered:
        pdfmetrics.registerFont(TTFont("Plex", str(FONT_DIR / "IBMPlexSansArabic-Regular.ttf")))
        pdfmetrics.registerFont(TTFont("PlexBold", str(FONT_DIR / "IBMPlexSansArabic-SemiBold.ttf")))
        _registered = True


class _Writer:
    def __init__(self, lang: str):
        self.ar = lang == "ar"
        align = TA_RIGHT if self.ar else TA_LEFT
        self.body = ParagraphStyle("b", fontName="Plex", fontSize=9, leading=13, alignment=align, textColor=INK)
        self.small = ParagraphStyle("s", parent=self.body, fontSize=8, leading=11, textColor=colors.HexColor("#55625F"))
        self.h1 = ParagraphStyle("h1", parent=self.body, fontName="PlexBold", fontSize=17, leading=24, textColor=GREEN)
        self.h2 = ParagraphStyle("h2", parent=self.body, fontName="PlexBold", fontSize=12, leading=18, textColor=GREEN,
                                 spaceBefore=8, spaceAfter=4)
        self.cell = ParagraphStyle("c", parent=self.body, fontSize=8.5, leading=11)
        self.cell_b = ParagraphStyle("cb", parent=self.cell, fontName="PlexBold")
        self.num = ParagraphStyle("n", parent=self.cell, alignment=TA_LEFT if self.ar else TA_RIGHT)

    def t(self, text: str) -> str:
        s = escape(str(text))
        return get_display(arabic_reshaper.reshape(s)) if self.ar else s

    def p(self, text: str, style: ParagraphStyle | None = None) -> Paragraph:
        return Paragraph(self.t(text), style or self.body)

    def money(self, baisa: int) -> str:
        return f"{format_omr(baisa)} OMR" if not self.ar else f"{format_omr(baisa)} ر.ع"

    def table(self, header: list[str], rows: list[list], widths: list[float], num_cols: set[int]) -> Table:
        def cell(v, i, bold=False):
            st = self.num if i in num_cols else (self.cell_b if bold else self.cell)
            return Paragraph(self.t(v), st)
        data = [[cell(h, i, True) for i, h in enumerate(header)]] + [[cell(v, i) for i, v in enumerate(r)] for r in rows]
        if self.ar:  # right-to-left column order
            data = [list(reversed(r)) for r in data]
            widths = list(reversed(widths))
        tbl = Table(data, colWidths=widths, repeatRows=1)
        tbl.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), MINT), ("LINEBELOW", (0, 0), (-1, 0), 0.8, GREEN),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F8F7F2")]),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("TOPPADDING", (0, 0), (-1, -1), 3),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 3), ("LINEBELOW", (0, -1), (-1, -1), 0.4, colors.HexColor("#D9DED9")),
        ]))
        return tbl


L = {
    "title": ("التقرير المالي", "Financial report"), "period": ("الفترة", "Period"),
    "generated": ("تاريخ الإصدار", "Generated"),
    "demo": ("بيانات تجريبية — ليست سجلات حقيقية", "DEMO DATA — not real records"),
    "pnl": ("الأرباح والخسائر", "Profit & loss"), "position": ("المركز النقدي والذمم (في نهاية الفترة)",
                                                             "Cash & balances (end of period)"),
    "gross_sales": ("إجمالي المبيعات", "Total sales"), "discounts": ("الخصومات", "Discounts"),
    "returns": ("المرتجعات", "Returns"), "net_sales": ("صافي المبيعات", "Net sales"),
    "other_income": ("إيرادات أخرى", "Other income"), "total_revenue": ("إجمالي الإيرادات", "Total revenue"),
    "cogs": ("تكلفة البضاعة المباعة", "Cost of goods sold"), "gross_profit": ("مجمل الربح", "Gross profit"),
    "expenses": ("المصروفات", "Expenses"), "net_profit": ("صافي الربح", "Net profit"),
    "net_margin": ("هامش الربح الصافي", "Net profit margin"),
    "cash_balance": ("الرصيد النقدي (نقد + بنك)", "Cash balance (cash + bank)"),
    "cash_in": ("النقد المستلم خلال الفترة", "Cash received in period"),
    "cash_out": ("النقد المدفوع خلال الفترة", "Cash paid in period"),
    "receivables": ("مبالغ مستحقة لك من العملاء", "Owed by customers"),
    "payables": ("مبالغ مستحقة عليك للموردين", "Owed to suppliers"),
    "item": ("البند", "Item"), "amount": ("المبلغ", "Amount"),
    "products": ("أكثر المنتجات ربحاً", "Most profitable products"), "product": ("المنتج", "Product"),
    "qty": ("الكمية", "Qty"), "revenue": ("الإيراد", "Revenue"), "cost": ("التكلفة", "Cost"), "profit": ("الربح", "Profit"),
    "exp_cats": ("أكبر فئات المصروفات", "Largest expense categories"), "category": ("الفئة", "Category"),
    "share": ("النسبة", "Share"), "monthly": ("الأداء الشهري", "Monthly performance"), "month": ("الشهر", "Month"),
    "growth": ("النمو", "Growth"), "txns": ("المعاملات", "Transactions"), "no": ("رقم", "No."),
    "date": ("التاريخ", "Date"), "type": ("النوع", "Type"), "party": ("الطرف", "Party"), "total": ("الإجمالي", "Total"),
    "paid": ("المدفوع", "Paid"), "outstanding": ("المتبقي", "Outstanding"), "method": ("الدفع", "Method"),
    "voided": ("ملغاة", "voided"), "truncated": ("تم عرض أول {n} معاملة فقط؛ صدّر Excel للقائمة الكاملة",
                                               "Showing the first {n} transactions; export Excel for the full list"),
    "note": ("الأرقام محسوبة آلياً من القيود المسجلة (قيد مزدوج) بالبيسة؛ الإيراد يشمل البيع الآجل غير المحصّل.",
             "Figures are computed from recorded double-entry postings in baisa; revenue includes unpaid credit sales."),
}

MAX_TXN_ROWS = 400


def _logo_flowable(logo: bytes, align: str) -> Image | None:
    """The stored logo is already a server re-encoded WebP; converted to PNG for the PDF (transparency kept)."""
    from PIL import Image as PILImage
    try:
        with PILImage.open(io.BytesIO(logo), formats=("WEBP",)) as im:
            png = io.BytesIO()
            im.convert("RGBA").save(png, "PNG")
            w, h = im.size
    except (OSError, ValueError):
        return None
    side = 20 * mm
    img = Image(io.BytesIO(png.getvalue()), width=side * min(1, w / h), height=side * min(1, h / w))
    img.hAlign = align
    return img


def build_pdf(*, lang: str, business_name: str, is_demo: bool, dash: DashboardOut, txns: list[TxnOut],
              logo: bytes | None = None) -> bytes:
    _fonts()
    w = _Writer(lang)
    i = 0 if w.ar else 1

    def lab(k: str) -> str:
        return L[k][i]

    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=14 * mm, rightMargin=14 * mm, topMargin=14 * mm,
                            bottomMargin=14 * mm, title=f"{business_name} — {lab('title')}", author="DAFTER AI")
    pnl, pos, cf = dash.pnl, dash.position, dash.cash_flow
    story: list = []
    if logo and (flow := _logo_flowable(logo, "RIGHT" if w.ar else "LEFT")):
        story += [flow, Spacer(1, 2 * mm)]
    story += [w.p(f"{business_name} — {lab('title')}", w.h1),
                   w.p(f"{lab('period')}: {dash.period['from']} → {dash.period['to']}"),
                   w.p(f"{lab('generated')}: {datetime.now(UTC).strftime('%Y-%m-%d %H:%M')} UTC", w.small)]
    if is_demo:
        story.append(w.p(lab("demo"), ParagraphStyle("demo", parent=w.cell_b, textColor=colors.HexColor("#8A6A2A"))))
    story.append(Spacer(1, 4 * mm))
    width = doc.width

    story.append(w.p(lab("pnl"), w.h2))
    margin = pnl["net_margin_pct"]
    rows = [[lab(k), w.money(pnl[k])] for k in ("gross_sales", "discounts", "returns", "net_sales", "other_income",
                                                 "total_revenue", "cogs", "gross_profit", "expenses", "net_profit")]
    rows.append([lab("net_margin"), f"{margin}%" if margin is not None else "—"])
    story.append(w.table([lab("item"), lab("amount")], rows, [width * 0.6, width * 0.4], {1}))

    story.append(w.p(lab("position"), w.h2))
    rows = [[lab("cash_balance"), w.money(pos["cash_balance"])], [lab("cash_in"), w.money(cf["cash_in_baisa"])],
            [lab("cash_out"), w.money(cf["cash_out_baisa"])], [lab("receivables"), w.money(pos["receivables"])],
            [lab("payables"), w.money(pos["payables"])]]
    story.append(w.table([lab("item"), lab("amount")], rows, [width * 0.6, width * 0.4], {1}))

    if dash.most_profitable:
        story.append(w.p(lab("products"), w.h2))
        rows = [[s.name, str(s.quantity_sold.normalize()), w.money(s.revenue_baisa), w.money(s.cost_baisa),
                 w.money(s.profit_baisa)] for s in dash.most_profitable]
        story.append(w.table([lab("product"), lab("qty"), lab("revenue"), lab("cost"), lab("profit")], rows,
                             [width * 0.32, width * 0.1, width * 0.193, width * 0.193, width * 0.194], {1, 2, 3, 4}))
    if dash.expense_categories:
        story.append(w.p(lab("exp_cats"), w.h2))
        rows = [[c["name_ar"] if w.ar else c["name_en"], w.money(c["total_baisa"]), f"{c['share_pct']}%"]
                for c in dash.expense_categories[:8]]
        story.append(w.table([lab("category"), lab("amount"), lab("share")], rows,
                             [width * 0.5, width * 0.3, width * 0.2], {1, 2}))

    story.append(w.p(lab("monthly"), w.h2))
    rows = [[m["month"], w.money(m["revenue_baisa"]), w.money(m["expenses_baisa"]), w.money(m["net_profit_baisa"]),
             f"{m['growth_pct']}%" if m["growth_pct"] is not None else "—"] for m in dash.monthly]
    story.append(w.table([lab("month"), lab("revenue"), lab("expenses"), lab("net_profit"), lab("growth")], rows,
                         [width * 0.16, width * 0.22, width * 0.22, width * 0.22, width * 0.18], {0, 1, 2, 3, 4}))

    story.append(w.p(f"{lab('txns')} ({len(txns)})", w.h2))
    shown = txns[:MAX_TXN_ROWS]
    rows = [[str(t.seq), t.txn_date.isoformat(),
             TYPE_LABELS[t.type][i] + (f" ({lab('voided')})" if t.status == "voided" else ""),
             t.party_name or "—", w.money(t.total_baisa), w.money(t.paid_total_baisa), w.money(t.outstanding_baisa),
             METHOD_LABELS[t.payment_method][i]] for t in shown]
    story.append(w.table([lab("no"), lab("date"), lab("type"), lab("party"), lab("total"), lab("paid"),
                          lab("outstanding"), lab("method")], rows,
                         [width * f for f in (0.06, 0.12, 0.17, 0.17, 0.13, 0.12, 0.12, 0.11)], {0, 1, 4, 5, 6}))
    if len(txns) > MAX_TXN_ROWS:
        story.append(w.p(lab("truncated").format(n=MAX_TXN_ROWS), w.small))
    story += [Spacer(1, 4 * mm), w.p(lab("note"), w.small)]

    def footer(canvas, d):
        canvas.saveState()
        canvas.setFont("Plex", 7.5)
        canvas.setFillColor(colors.HexColor("#7A8784"))
        canvas.drawString(14 * mm, 8 * mm, f"DAFTER AI · {d.page}")
        if is_demo:
            canvas.setFillColor(GOLD)
            canvas.drawRightString(A4[0] - 14 * mm, 8 * mm, "DEMO DATA")
        canvas.restoreState()

    doc.build(story, onFirstPage=footer, onLaterPages=footer)
    return buf.getvalue()
