"""Financial passport PDF (ReportLab, Arabic shaped + bidi, IBM Plex Sans Arabic). Renders ONLY the sections in
the given snapshot (the shared subset when sharing). Prints the data-basis statement prominently, the verification
code and a QR code of the verification URL. Built with ReportLab's invariant mode so the same snapshot always
produces the same bytes (the SHA-256 of a shared PDF is stored and can be checked on the verification page)."""

from __future__ import annotations

import io

from reportlab import rl_config
from reportlab.graphics.barcode.qr import QrCodeWidget
from reportlab.graphics.shapes import Drawing
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import KeepTogether, SimpleDocTemplate, Spacer, Table, TableStyle

from app.reports.pdf import GOLD, GREEN, MINT, _fonts, _Writer

SECTOR = {"sweets_bakery": ("الحلويات والمخبوزات", "Sweets & bakery"), "home_food": ("الأكلات المنزلية", "Home food"),
          "perfume_incense": ("العطور والبخور", "Perfume & incense"), "clothing_fashion": ("الملابس والأزياء",
              "Clothing & fashion"),
          "handicrafts": ("الحرف اليدوية", "Handicrafts"), "cafe": ("المقاهي", "Cafés"),
          "small_store": ("المتاجر الصغيرة", "Small stores"), "agriculture": ("المنتجات الزراعية", "Agriculture"),
          "services": ("الخدمات", "Services"), "other": ("أخرى", "Other")}
WILAYAT = {"ibra": ("إبراء", "Ibra"), "al_mudhaibi": ("المضيبي", "Al Mudhaibi"), "bidiyah": ("بدية", "Bidiyah"),
           "al_qabil": ("القابل", "Al Qabil"), "wadi_bani_khalid": ("وادي بني خالد", "Wadi Bani Khalid"),
           "dima_wa_attaiyin": ("دماء والطائيين", "Dema Wa Thaieen"), "sinaw": ("سناو", "Sinaw"),
           "other": ("أخرى", "Other")}
PAY = {"cash": ("نقداً", "Cash"), "bank_transfer": ("تحويل بنكي", "Bank transfer"), "credit": ("آجل", "Credit")}
HEALTH = {"profitability": ("الربحية", "Profitability"), "revenue_stability": ("استقرار الإيرادات", "Revenue stability"),
          "expense_control": ("ضبط المصاريف", "Expense control"), "cash_flow": ("التدفق النقدي", "Cash flow"),
          "collection": ("التحصيل", "Collection"), "record_completeness": ("اكتمال السجلات", "Record completeness")}
BAND = {"strong": ("قوي", "Strong"), "fair": ("متوسط", "Fair"), "attention": ("يحتاج انتباه", "Needs attention")}
SECTION = {"profile": ("ملف المشروع ونشاطه", "Business profile & activity"), "revenue": ("الإيرادات التاريخية",
    "Historical revenue"),
           "expenses": ("المصاريف التاريخية", "Historical expenses"), "profit": ("اتجاه الأرباح", "Profit trend"),
           "cash_flow": ("التدفق النقدي", "Cash flow"), "indicators": ("المؤشرات المالية", "Financial indicators"),
           "completeness": ("اكتمال السجلات", "Record completeness"), "health": ("ملخص صحة المشروع",
               "Business health summary")}
L = {
    "title": ("الجواز المالي الرقمي", "Digital Financial Passport"),
    "demo": ("بيانات تجريبية اصطناعية — ليست سجلات حقيقية", "SYNTHETIC DEMO DATA — not real records"),
    "basis_h": ("أساس البيانات", "Data basis"),
    "period": ("فترة التقرير", "Reporting period"), "months": ("عدد الأشهر المكتملة", "complete months"),
    "generated": ("تاريخ الإصدار", "Generated"), "version": ("الإصدار", "Version"), "id": ("رقم الجواز", "Passport ID"),
    "sections": ("الأقسام المضمّنة", "Sections included"),
    "shared": ("مُشارك مع", "Shared with"), "until": ("حتى", "until"), "consent": ("رقم الموافقة", "Consent ID"),
    "name": ("الاسم", "Name"), "sector": ("النشاط", "Sector"), "wilayat": ("الولاية", "Wilayat"),
    "products": ("المنتجات/الخدمات", "Products/services"), "payments": ("طرق الدفع", "Payment methods"),
    "first": ("أول سجل", "First record"), "since": ("على دفتر منذ", "On DAFTER since"),
    "month": ("الشهر", "Month"), "revenue": ("الإيرادات", "Revenue"), "expenses": ("المصاريف", "Expenses"),
    "net": ("صافي الربح", "Net profit"), "margin": ("الهامش", "Margin"), "cash_in": ("داخل نقدي", "Cash in"),
    "cash_out": ("خارج نقدي", "Cash out"), "total": ("الإجمالي", "Total"), "avg": ("المتوسط الشهري", "Monthly average"),
    "top_cats": ("أكبر فئات المصاريف", "Largest expense categories"), "category": ("الفئة", "Category"),
    "amount": ("المبلغ", "Amount"), "share": ("النسبة", "Share"), "item": ("البند", "Item"), "value": ("القيمة", "Value"),
    "net_margin": ("هامش الربح الصافي", "Net profit margin"), "gross_margin": ("الهامش الإجمالي", "Gross margin"),
    "expense_ratio": ("نسبة المصاريف إلى الإيرادات", "Expenses to revenue"),
    "growth": ("نمو الإيرادات (آخر 3 أشهر مقابل الثلاثة السابقة)", "Revenue growth (last 3 vs previous 3 months)"),
    "cv": ("تذبذب الإيرادات الشهرية (معامل الاختلاف)", "Monthly revenue volatility (CV)"),
    "cover": ("أشهر يغطيها النقد من المصاريف النقدية", "Months of cash spending covered by cash"),
    "cash_end": ("الرصيد النقدي في نهاية الفترة", "Cash balance at period end"),
    "recv": ("مستحق من العملاء (نهاية الفترة)", "Owed by customers (period end)"),
    "pay": ("مستحق للموردين (نهاية الفترة)", "Owed to suppliers (period end)"),
    "profitable": ("أشهر رابحة", "Profitable months"),
    "m_records": ("أشهر فيها سجلات", "Months with records"), "txns": ("عدد المعاملات", "Transactions"),
    "with_cost": ("مبيعات منتجات لها تكلفة مسجلة", "Product sales with a recorded cost"),
    "rc_score": ("درجة اكتمال السجلات", "Record completeness score"),
    "score": ("المؤشر", "Score"), "band": ("التصنيف", "Band"), "component": ("المكوّن", "Component"),
    "health_na": ("لا يُحسب المؤشر: البيانات غير كافية", "Not calculated: insufficient data"),
    "health_disc": ("مؤشر داخلي لدعم إدارة المشروع فقط — ليس تصنيفاً ائتمانياً رسمياً ولا قراراً بأهلية التمويل.",
                    "An internal business-support indicator only — not an official credit score or a financing "
                    "eligibility decision."),
    "verify_h": ("التحقق من الوثيقة", "Document verification"), "code": ("رمز التحقق", "Verification code"),
    "verify_note": ("يثبت الرمز أن هذه الوثيقة لم تتغير منذ إصدارها من دفتر، ولا يثبت صحة الأرقام المدخلة ذاتياً.",
                    "The code proves this document is unchanged since DAFTER generated it; it does not prove the "
                    "accuracy of the self-reported figures."),
    "na": ("—", "—"), "no_decision": ("لا يتضمن هذا التقرير أي قرار تمويلي، والقرار للجهة المموّلة وحدها.",
                                     "This report contains no financing decision; any decision rests with the financing "
                                     "organization alone."),
}


def build_passport_pdf(snap: dict, *, lang: str, verify_url: str, code: str, share: dict | None = None) -> bytes:
    _fonts()
    rl_config.invariant = 1   # deterministic output (fixed document ID / creation date)
    w = _Writer(lang)
    i = 0 if w.ar else 1
    lab = lambda k: L[k][i]  # noqa: E731
    sec = snap["sections"]
    prof = sec["profile"]
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=14 * mm, rightMargin=14 * mm, topMargin=14 * mm,
                            bottomMargin=16 * mm, title=f"{lab('title')} — {prof['name']}", author="DAFTER AI")
    width = doc.width
    money = lambda b: w.money(int(b))  # noqa: E731
    pct = lambda v: f"{v}%" if v is not None else "—"  # noqa: E731
    story: list = [w.p(f"{lab('title')} — {prof['name']}", w.h1)]
    if snap.get("is_demo"):
        story.append(w.p(lab("demo"), ParagraphStyle("demo", parent=w.cell_b, textColor=colors.HexColor("#8A6A2A"))))
    basis = snap["data_basis"]["ar" if w.ar else "en"]
    box = Table([[w.p(f"{lab('basis_h')}: {basis}", w.cell_b)]], colWidths=[width])
    box.setStyle(TableStyle([("BOX", (0, 0), (-1, -1), 1, GOLD), ("BACKGROUND", (0, 0), (-1, -1),
        colors.HexColor("#FBF6EA")),
                             ("TOPPADDING", (0, 0), (-1, -1), 6), ("BOTTOMPADDING", (0, 0), (-1, -1), 6)]))
    story += [Spacer(1, 2 * mm), box, Spacer(1, 3 * mm)]
    p = snap["period"]
    meta = [[lab("period"), f"{p['from']} → {p['to']} ({lab('months')}: {p['months']})" if w.ar
             else f"{p['from']} → {p['to']} ({p['months']} {lab('months')})"],
            [lab("generated"), snap["generated_at"].replace("T", " ").replace("+00:00", " UTC")],
            [lab("version"), str(snap["version"])], [lab("id"), snap["passport_id"]],
            [lab("sections"), "، ".join(SECTION[s][i] for s in sec) if w.ar else ", ".join(SECTION[s][i] for s in sec)]]
    if share:
        meta += [[lab("shared"),
            f"{share['organization']} — {lab('until')} {share['expires_at'][:16].replace('T', ' ')} UTC"],
                 [lab("consent"), share["consent_id"]]]
    story.append(w.table([lab("item"), lab("value")], meta, [width * 0.3, width * 0.7], set()))

    story.append(w.p(SECTION["profile"][i], w.h2))
    rows = [[lab("name"), prof["name"]], [lab("sector"), SECTOR.get(prof["sector"], (prof["sector"],) * 2)[i]],
            [lab("wilayat"), WILAYAT.get(prof["wilayat"], (prof["wilayat"],) * 2)[i]],
            [lab("products"), prof.get("products_description") or "—"],
            [lab("payments"), ", ".join(PAY.get(m, (m, m))[i] for m in prof.get("payment_methods", [])) or "—"],
            [lab("first"), prof.get("first_record") or "—"], [lab("since"), prof.get("on_dafter_since") or "—"]]
    story.append(w.table([lab("item"), lab("value")], rows, [width * 0.3, width * 0.7], set()))

    # one monthly table with the columns of the shared sections
    cols: list[tuple[str, str, str]] = []   # (label, section, field)
    if "revenue" in sec:
        cols.append((lab("revenue"), "revenue", "revenue_baisa"))
    if "expenses" in sec:
        cols.append((lab("expenses"), "expenses", "expenses_baisa"))
    if "profit" in sec:
        cols += [(lab("net"), "profit", "net_profit_baisa"), (lab("margin"), "profit", "margin_pct")]
    if "cash_flow" in sec:
        cols += [(lab("cash_in"), "cash_flow", "cash_in_baisa"), (lab("cash_out"), "cash_flow", "cash_out_baisa")]
    if cols:
        months = [m["month"] for m in sec[cols[0][1]]["monthly"]]
        idx = {(s, m["month"]): m for s in {c[1] for c in cols} for m in sec[s]["monthly"]}
        rows = [[mo] + [pct(idx[(s, mo)][f]) if f == "margin_pct" else money(idx[(s, mo)][f]) for _, s, f in cols]
                for mo in months]
        tot = [lab("total")]
        for _, s, f in cols:
            tot.append(pct(sec["profit"]["net_margin_pct"]) if f == "margin_pct" else money(
                sec[s]["total_baisa"] if f in ("revenue_baisa", "expenses_baisa", "net_profit_baisa")
                else sec[s]["total_in_baisa"] if f == "cash_in_baisa" else sec[s]["total_out_baisa"]))
        rows.append(tot)
        titles = [SECTION[s][i] for s in ("revenue", "expenses", "profit", "cash_flow") if s in sec]
        story.append(w.p(" · ".join(titles), w.h2))
        n = len(cols) + 1
        story.append(w.table([lab("month")] + [c[0] for c in cols], rows,
            [width * 0.14] + [width * 0.86 / (n - 1)] * (n - 1),
                             set(range(n))))
        extra = []
        if "revenue" in sec:
            extra.append([f"{lab('revenue')} — {lab('avg')}", money(sec["revenue"]["average_monthly_baisa"])])
        if "expenses" in sec:
            extra.append([f"{lab('expenses')} — {lab('avg')}", money(sec["expenses"]["average_monthly_baisa"])])
        if "profit" in sec:
            extra.append([lab("profitable"), f"{sec['profit']['profitable_months']} / {sec['profit']['months']}"])
        if "cash_flow" in sec:
            extra.append([lab("cash_end"), money(sec["cash_flow"]["cash_balance_end_baisa"])])
        story += [Spacer(1, 2 * mm), w.table([lab("item"), lab("value")], extra, [width * 0.6, width * 0.4], {1})]
    if "expenses" in sec and sec["expenses"]["top_categories"]:
        story.append(w.p(lab("top_cats"), w.h2))
        rows = [[c["name_ar"] if w.ar else c["name_en"], money(c["total_baisa"]), pct(c["share_pct"])]
                for c in sec["expenses"]["top_categories"]]
        story.append(w.table([lab("category"), lab("amount"), lab("share")], rows, [width * 0.5, width * 0.3, width * 0.2],
                             {1, 2}))
    if "indicators" in sec:
        ind = sec["indicators"]
        story.append(w.p(SECTION["indicators"][i], w.h2))
        rows = [[lab("net_margin"), pct(ind["net_margin_pct"])], [lab("gross_margin"), pct(ind["gross_margin_pct"])],
                [lab("expense_ratio"), pct(ind["expense_ratio_pct"])], [lab("growth"), pct(ind["revenue_growth_pct"])],
                [lab("cv"), pct(ind["revenue_volatility_cv_pct"])], [lab("cover"), ind["cash_cover_months"] or "—"],
                [lab("cash_end"), money(ind["cash_balance_end_baisa"])], [lab("recv"), money(ind["receivables_end_baisa"])],
                [lab("pay"), money(ind["payables_end_baisa"])]]
        story.append(w.table([lab("item"), lab("value")], rows, [width * 0.65, width * 0.35], {1}))
    if "completeness" in sec:
        c = sec["completeness"]
        story.append(w.p(SECTION["completeness"][i], w.h2))
        rows = [[lab("m_records"), f"{c['months_with_records']} / {c['months_in_period']}"], [lab("txns"),
            str(c["transactions"])],
                [lab("with_cost"), pct(c["sales_with_cost_pct"])],
                [lab("rc_score"),
                    "—" if c["record_completeness_score"] is None else f"{c['record_completeness_score']} / 100"]]
        story.append(w.table([lab("item"), lab("value")], rows, [width * 0.65, width * 0.35], {1}))
    if "health" in sec and sec["health"]:
        hl = sec["health"]
        story.append(w.p(SECTION["health"][i], w.h2))
        if hl["status"] == "ok":
            rows = [[lab("score"), f"{hl['score']} / 100 — {BAND[hl['band']][i]}"]] + [
                [HEALTH[c["code"]][i], "—" if not c["available"] else str(c["score"])] for c in hl["components"]]
            story.append(w.table([lab("component"), lab("score")], rows, [width * 0.65, width * 0.35], {1}))
        else:
            story.append(w.p(lab("health_na")))
        story.append(w.p(lab("health_disc"), w.small))

    qr = QrCodeWidget(verify_url)
    b = qr.getBounds()
    d = Drawing(26 * mm, 26 * mm, transform=[26 * mm / (b[2] - b[0]), 0, 0, 26 * mm / (b[3] - b[1]), 0, 0])
    d.add(qr)
    vt = [[d, [w.p(lab("verify_h"), w.cell_b), w.p(f"{lab('code')}: {code}", w.cell_b), w.p(verify_url, w.small),
               w.p(lab("verify_note"), w.small), w.p(lab("no_decision"), w.small)]]]
    if w.ar:
        vt = [list(reversed(vt[0]))]
    vtab = Table(vt, colWidths=[30 * mm, width - 30 * mm] if not w.ar else [width - 30 * mm, 30 * mm])
    vtab.setStyle(TableStyle([("BOX", (0, 0), (-1, -1), 0.8, GREEN), ("BACKGROUND", (0, 0), (-1, -1), MINT),
                              ("VALIGN", (0, 0), (-1, -1), "MIDDLE")]))
    story += [Spacer(1, 5 * mm), KeepTogether([vtab])]

    def footer(canvas, dd):
        canvas.saveState()
        canvas.setFont("Plex", 7.5)
        canvas.setFillColor(colors.HexColor("#7A8784"))
        canvas.drawString(14 * mm, 8 * mm, f"DAFTER AI · {code} · {dd.page}")
        canvas.drawRightString(A4[0] - 14 * mm, 8 * mm,
            "SELF-REPORTED · NOT AUDITED" + (" · DEMO DATA" if snap.get("is_demo") else ""))
        canvas.restoreState()

    merged: list = []   # keep each section heading on the same page as its first table
    k = 0
    while k < len(story):
        if getattr(story[k], "style", None) is w.h2 and k + 1 < len(story):
            merged.append(KeepTogether([story[k], story[k + 1]]))
            k += 2
        else:
            merged.append(story[k])
            k += 1
    doc.build(merged, onFirstPage=footer, onLaterPages=footer)
    rl_config.invariant = 0
    return buf.getvalue()
