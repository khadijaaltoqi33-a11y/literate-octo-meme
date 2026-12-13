# ruff: noqa: E501  (bilingual text templates)
"""Proactive monitoring and recommendation engine (Phase 4).

Every detector is a deterministic rule over figures computed by code from the ledger. A finding carries:
  1. what was detected            -> text.detected
  2. the supporting figures       -> evidence (raw numbers, rendered by the UI)
  3. why it matters               -> text.why
  4. a suggested next action      -> text.action + action.link (an in-app link ONLY; nothing is executed)
  5. estimated impact             -> impact, only when it follows directly from the figures (else None)
  6. confidence / uncertainty     -> confidence + confidence_reason

Detectors never fire on missing data: each one states its minimum data requirement and stays silent below it.
The engine never moves money, changes prices, shares data or writes transactions; it only writes
recommendations and notifications.
"""

from __future__ import annotations

import re
import statistics
import uuid
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import func, select

from app.finance.calc import pct, profit_and_loss
from app.finance.deps import Ctx
from app.finance.reports import balances, cash_flow, product_stats
from app.finance.transactions import today_muscat
from app.intel import service
from app.intel.series import History, build_history, month_end
from app.models import (
    BusinessMember,
    Category,
    MonitorSettings,
    Notification,
    OpenItem,
    Party,
    Product,
    Recommendation,
    Transaction,
)

D = Decimal
SEV_RANK = {"info": 0, "warning": 1, "serious": 2, "critical": 3}
LINK_RE = re.compile(r"^/app(/[a-z]+)*(/[0-9a-f-]{36})?(\?[a-z_]+=[\w-]+(&[a-z_]+=[\w-]+)*)?$")
# State-based codes: re-evaluated on every run; an active one that no longer applies becomes `resolved`.
STATE_CODES = ("uncollected_receivables", "cash_shortfall", "low_cash", "price_below_cost", "missing_costs",
               "no_recent_records")
EXPENSE_MIN_ABS = 5_000          # ignore category rises smaller than 5.000 OMR
ANOMALY_MIN_HISTORY = 5
ROBUST_Z = D("3.5")


def omr(b: int) -> str:
    sign = "-" if b < 0 else ""
    a = abs(int(b))
    return f"{sign}{a // 1000}.{a % 1000:03d}"


# definite Arabic forms for system expense categories ("مصاريف التغليف"); custom categories are quoted instead
DEFINITE_AR = {"rent": "الإيجار", "utilities": "الكهرباء والماء", "transport": "النقل والتوصيل", "packaging": "التغليف",
               "marketing": "التسويق والإعلان", "wages": "الأجور والمساعدة", "telecom": "الاتصالات والإنترنت",
               "maintenance": "الصيانة", "fees": "الرسوم والتراخيص", "supplies": "المستلزمات والأدوات",
               "other_expense": "المصروفات الأخرى"}


def cat_ar(key: str, name: str) -> str:
    return DEFINITE_AR.get(key, f"«{name}»")


def week_key(d: date) -> str:
    y, w, _ = d.isocalendar()
    return f"{y}-W{w:02d}"


@dataclass
class Finding:
    code: str
    kind: str
    severity: str
    period_key: str
    evidence: dict
    confidence: str
    confidence_reason: str
    action_code: str
    link: str
    subject_key: str = ""
    impact: dict | None = None
    text: dict = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not LINK_RE.match(self.link):
            raise ValueError(f"action link not allowed: {self.link}")


# ---------------------------------------------------------------------------------------------- texts
def render(f: Finding) -> dict:
    """Bilingual texts from templates filled with code-computed numbers."""
    e, c = f.evidence, f.code
    T: dict[str, tuple[dict, dict]] = {}
    if c == "expense_category_rise":
        ca = cat_ar(e["category_key"], e["category_ar"])
        T[c] = ({"title": f"ارتفاع مصاريف {ca}",
                 "detected": f"لاحظت إن مصاريف {ca} ارتفعت في {e['month']} إلى {omr(e['amount_baisa'])} ر.ع "
                             f"مقارنة بـ {omr(e['previous_baisa'])} ر.ع في الشهر الماضي (+{e['increase_pct']}٪).",
                 "why": "ارتفاع بند واحد بهذا الشكل يقلل الربح مباشرة إذا لم يقابله ارتفاع في المبيعات.",
                 "action": f"راجع معاملات {ca} لهذا الشهر وتأكد إن كانت الزيادة مؤقتة أو تحتاج مورداً أرخص."},
                {"title": f"{e['category_en']} expenses increased",
                 "detected": f"{e['category_en']} expenses rose to {omr(e['amount_baisa'])} OMR in {e['month']} "
                             f"from {omr(e['previous_baisa'])} OMR the month before (+{e['increase_pct']}%).",
                 "why": "A jump in one cost line reduces profit directly unless sales rise too.",
                 "action": f"Review this month's {e['category_en']} transactions; check whether the rise is one-off."})
    elif c == "margin_squeeze":
        T[c] = ({"title": "المبيعات زادت لكن الهامش انخفض",
                 "detected": f"مبيعاتك زادت {e['revenue_growth_pct']}٪ في {e['month']}، لكن هامش الربح انخفض من "
                             f"{e['previous_margin_pct']}٪ إلى {e['margin_pct']}٪ بسبب ارتفاع التكاليف "
                             f"({e['expenses_growth_pct']}٪+).",
                 "why": "تبيع أكثر لكن تربح أقل من كل ريال؛ استمرار ذلك يأكل الربح رغم النمو.",
                 "action": "قارن تكلفة الوحدة بأسعار البيع الحالية، وراجع أكبر بنود المصاريف."},
                {"title": "Sales grew but margin fell",
                 "detected": f"Revenue grew {e['revenue_growth_pct']}% in {e['month']} but net margin fell from "
                             f"{e['previous_margin_pct']}% to {e['margin_pct']}% because costs rose faster "
                             f"(+{e['expenses_growth_pct']}%).",
                 "why": "You are selling more but keeping less of each rial.",
                 "action": "Compare unit costs with current prices and review the largest expense lines."})
    elif c == "uncollected_receivables":
        names = "، ".join(x["name"] for x in e["top"])
        names_en = ", ".join(x["name"] for x in e["top"])
        T[c] = ({"title": "مبالغ غير محصلة من زبائن",
                 "detected": f"عندك {omr(e['overdue_baisa'])} ر.ع غير محصلة منذ أكثر من {e['days']} يوماً "
                             f"(من إجمالي ديون {omr(e['receivables_baisa'])} ر.ع)، أكبرها عند: {names}.",
                 "why": "الديون المتأخرة نقد محجوز؛ كلما طالت المدة صعب تحصيلها.",
                 "action": "تواصل مع الزبائن الأكبر ديناً وسجّل أي تحصيل في دفتر."},
                {"title": "Uncollected customer balances",
                 "detected": f"{omr(e['overdue_baisa'])} OMR has been outstanding for over {e['days']} days "
                             f"(total receivables {omr(e['receivables_baisa'])} OMR); largest: {names_en}.",
                 "why": "Overdue balances are cash you cannot use, and get harder to collect over time.",
                 "action": "Contact the largest debtors and record collections in Dafter."})
    elif c == "cash_shortfall":
        likely = e["shortfall"] == "likely"
        T[c] = ({"title": "احتمال نقص في السيولة" if not likely else "نقص متوقع في السيولة",
                 "detected": (f"بناءً على التدفقات الحالية، قد تواجه نقصاً في السيولة في {e['month']}: الرصيد المتوقع "
                              f"{omr(e['projected_baisa'])} ر.ع" + ("" if likely else " في السيناريو المتحفظ") +
                              f" (الرصيد الآن {omr(e['cash_now_baisa'])} ر.ع)."),
                 "why": "نقص النقد يعني صعوبة في دفع الموردين والمصاريف في وقتها حتى لو كان المشروع مربحاً.",
                 "action": "راجع خطة التدفق النقدي: حصّل الديون، أجّل المشتريات غير الضرورية، أو جهّز تمويلاً قصيراً."},
                {"title": "Possible cash shortfall" if not likely else "Cash shortfall expected",
                 "detected": (f"Based on current flows, cash may fall to {omr(e['projected_baisa'])} OMR in {e['month']}"
                              + ("" if likely else " in the cautious scenario") +
                              f" (now {omr(e['cash_now_baisa'])} OMR)."),
                 "why": "Running out of cash makes it hard to pay suppliers on time even when the business is profitable.",
                 "action": "Review the cash plan: collect receivables, defer non-essential purchases or arrange short funding."})
    elif c == "low_cash":
        T[c] = ({"title": "الرصيد النقدي تحت الحد الذي حددته",
                 "detected": f"رصيدك النقدي {omr(e['cash_baisa'])} ر.ع أقل من الحد الأدنى الذي حددته "
                             f"({omr(e['threshold_baisa'])} ر.ع).",
                 "why": "حددت هذا الحد كهامش أمان لمصاريفك.",
                 "action": "راجع التدفق النقدي المتوقع والديون المستحقة لك."},
                {"title": "Cash below your threshold",
                 "detected": f"Cash balance {omr(e['cash_baisa'])} OMR is below your threshold ({omr(e['threshold_baisa'])} OMR).",
                 "why": "You set this threshold as your safety buffer.",
                 "action": "Review the cash forecast and money owed to you."})
    elif c == "high_margin_product":
        T[c] = ({"title": f"{e['name']} يحقق هامشاً أعلى",
                 "detected": f"«{e['name']}» يحقق هامش ربح {e['margin_pct']}٪ مقارنة بمتوسط {e['average_margin_pct']}٪ "
                             f"لبقية المنتجات خلال آخر {e['months']} أشهر.",
                 "why": "التركيز على المنتجات الأعلى هامشاً يرفع الربح بدون زيادة كبيرة في الجهد.",
                 "action": "فكّر في إبرازه أكثر في عروضك أو زيادة إنتاجه إذا كان الطلب متوفراً."},
                {"title": f"{e['name']} earns a higher margin",
                 "detected": f"'{e['name']}' earned a {e['margin_pct']}% margin vs {e['average_margin_pct']}% for the other "
                             f"products over the last {e['months']} months.",
                 "why": "Selling more of high-margin products raises profit without much extra effort.",
                 "action": "Consider promoting it more or producing more if demand allows."})
    elif c == "price_below_cost":
        T[c] = ({"title": f"سعر {e['name']} أقل من تكلفته",
                 "detected": f"سعر بيع «{e['name']}» {omr(e['price_baisa'])} ر.ع بينما تكلفته المسجلة "
                             f"{omr(e['unit_cost_baisa'])} ر.ع.",
                 "why": "كل وحدة تُباع بهذا السعر تخسرك مالاً.",
                 "action": "افتح حاسبة التسعير لمراجعة السعر. لن يتغير أي سعر إلا إذا اعتمدته أنت."},
                {"title": f"{e['name']} is priced below cost",
                 "detected": f"'{e['name']}' sells for {omr(e['price_baisa'])} OMR but its recorded cost is "
                             f"{omr(e['unit_cost_baisa'])} OMR.",
                 "why": "Every unit sold at this price loses money.",
                 "action": "Open the pricing calculator to review it. No price changes unless you approve it."})
    elif c == "expense_anomaly":
        T[c] = ({"title": "مصروف غير معتاد",
                 "detected": f"المعاملة رقم {e['seq']} ({e['category_ar']}) بتاريخ {e['date']} بمبلغ "
                             f"{omr(e['amount_baisa'])} ر.ع أعلى بكثير من المعتاد لهذا البند "
                             f"(الوسيط {omr(e['median_baisa'])} ر.ع من {e['history']} معاملة).",
                 "why": "قد يكون مصروفاً استثنائياً مبرراً، أو خطأ في الإدخال يؤثر على أرقامك.",
                 "action": "افتح المعاملة وتأكد من المبلغ والتصنيف."},
                {"title": "Unusual expense",
                 "detected": f"Transaction #{e['seq']} ({e['category_en']}) on {e['date']} for {omr(e['amount_baisa'])} OMR "
                             f"is far above the usual for this category (median {omr(e['median_baisa'])} OMR "
                             f"over {e['history']} transactions).",
                 "why": "It may be a justified one-off, or an entry error that distorts your figures.",
                 "action": "Open the transaction and check the amount and category."})
    elif c == "revenue_anomaly":
        up = e["direction"] == "up"
        T[c] = ({"title": "إيراد شهري غير معتاد",
                 "detected": f"إيراد {e['month']} ({omr(e['revenue_baisa'])} ر.ع) " +
                             ("أعلى" if up else "أقل") + f" بكثير من المعتاد (الوسيط {omr(e['median_baisa'])} ر.ع "
                             f"لآخر {e['history']} أشهر).",
                 "why": "تغير حاد قد يكون موسمياً أو حدثاً استثنائياً أو نقصاً في التسجيل.",
                 "action": "تأكد أن كل مبيعات الشهر مسجلة، وحدد سبب التغير."},
                {"title": "Unusual monthly revenue",
                 "detected": f"Revenue in {e['month']} ({omr(e['revenue_baisa'])} OMR) is far " + ("above" if up else "below")
                             + f" the usual (median {omr(e['median_baisa'])} OMR over {e['history']} months).",
                 "why": "A sharp change can be seasonal, a one-off event, or missing records.",
                 "action": "Check that all sales are recorded and identify the cause."})
    elif c == "revenue_drop":
        T[c] = ({"title": "انخفاض المبيعات",
                 "detected": f"إيراد {e['month']} {omr(e['revenue_baisa'])} ر.ع، أقل بـ {e['drop_pct']}٪ من متوسط "
                             f"الأشهر الثلاثة السابقة ({omr(e['average_baisa'])} ر.ع).",
                 "why": "استمرار الانخفاض يقلل النقد المتاح للمصاريف الثابتة.",
                 "action": "اسأل المساعد «ليش الأرباح انخفضت؟» لمعرفة البنود الأكثر تأثيراً."},
                {"title": "Revenue dropped",
                 "detected": f"Revenue in {e['month']} was {omr(e['revenue_baisa'])} OMR, {e['drop_pct']}% below the "
                             f"previous 3-month average ({omr(e['average_baisa'])} OMR).",
                 "why": "A continued drop leaves less cash for fixed costs.",
                 "action": "Ask the assistant 'why did profit drop?' to see the main drivers."})
    elif c == "missing_costs":
        T[c] = ({"title": "مبيعات بدون تكلفة مسجلة",
                 "detected": f"{e['share_pct']}٪ من مبيعات المنتجات في آخر 3 أشهر سُجلت بدون تكلفة وحدة.",
                 "why": "بدون التكلفة يظهر الربح أعلى من حقيقته.",
                 "action": "أضف تكلفة الوحدة للمنتجات من صفحة المنتجات."},
                {"title": "Sales without recorded cost",
                 "detected": f"{e['share_pct']}% of product sales in the last 3 months have no unit cost.",
                 "why": "Without costs, profit looks higher than it really is.",
                 "action": "Add unit costs on the products page."})
    elif c == "no_recent_records":
        T[c] = ({"title": "لا توجد معاملات حديثة",
                 "detected": f"آخر معاملة مسجلة كانت بتاريخ {e['last_date']} (قبل {e['days']} يوماً).",
                 "why": "التحليلات والتنبيهات تعتمد على اكتمال السجلات.",
                 "action": "سجّل مبيعات ومصاريف الأيام الماضية، ولو بالصوت عبر المساعد."},
                {"title": "No recent records",
                 "detected": f"The last recorded transaction is from {e['last_date']} ({e['days']} days ago).",
                 "why": "Analysis and alerts depend on complete records.",
                 "action": "Record recent sales and expenses, even by voice with the assistant."})
    elif c == "weekly_summary":
        T[c] = ({"title": f"ملخص الأسبوع {e['from']} – {e['to']}",
                 "detected": f"المبيعات {omr(e['revenue_baisa'])} ر.ع، المصاريف {omr(e['expenses_baisa'])} ر.ع، "
                             f"صافي الربح {omr(e['net_profit_baisa'])} ر.ع، صافي النقد {omr(e['net_cash_baisa'])} ر.ع.",
                 "why": f"مقارنة بالأسبوع السابق: المبيعات {omr(e['previous_revenue_baisa'])} ر.ع وصافي الربح "
                        f"{omr(e['previous_net_profit_baisa'])} ر.ع. لديك {e['open_recommendations']} تنبيه مفتوح.",
                 "action": "افتح صفحة الرؤى الذكية للتفاصيل."},
                {"title": f"Weekly summary {e['from']} – {e['to']}",
                 "detected": f"Revenue {omr(e['revenue_baisa'])} OMR, expenses {omr(e['expenses_baisa'])} OMR, net profit "
                             f"{omr(e['net_profit_baisa'])} OMR, net cash {omr(e['net_cash_baisa'])} OMR.",
                 "why": f"Previous week: revenue {omr(e['previous_revenue_baisa'])} OMR, net profit "
                        f"{omr(e['previous_net_profit_baisa'])} OMR. {e['open_recommendations']} open alerts.",
                 "action": "Open Smart Insights for details."})
    elif c == "monthly_health":
        s = e.get("score")
        T[c] = ({"title": f"تقرير صحة المشروع — {e['month']}",
                 "detected": (f"مؤشر صحة المشروع {s}/100" + (f" (كان {e['previous_score']})" if e.get("previous_score")
                                                              is not None else "") + f". إيراد الشهر {omr(e['revenue_baisa'])} "
                              f"ر.ع وصافي الربح {omr(e['net_profit_baisa'])} ر.ع.") if s is not None else
                             "لا توجد بيانات كافية بعد لحساب مؤشر صحة المشروع.",
                 "why": "مؤشر داخلي لمساعدتك على المتابعة، وليس تصنيفاً ائتمانياً.",
                 "action": "افتح صفحة الرؤى الذكية لرؤية المكونات ونقاط التحسين."},
                {"title": f"Business health report — {e['month']}",
                 "detected": (f"Business health {s}/100" + (f" (was {e['previous_score']})" if e.get("previous_score")
                                                            is not None else "") + f". Revenue {omr(e['revenue_baisa'])} OMR, "
                              f"net profit {omr(e['net_profit_baisa'])} OMR.") if s is not None else
                             "Not enough data yet to compute the business health indicator.",
                 "why": "An internal indicator to help you follow up, not a credit score.",
                 "action": "Open Smart Insights for components and improvement points."})
    ar, en = T[c]
    return {"ar": ar, "en": en}


# ---------------------------------------------------------------------------------------------- detectors
def _gpct(cur: int, prev: int) -> Decimal:
    return (D(cur - prev) * 100 / D(prev)).quantize(D("0.1"), ROUND_HALF_UP)


def detect_expense_rise(h: History, threshold_pct: int) -> list[Finding]:
    """Needs 2 complete months. Fires when a category's last-month total is >= threshold % above the previous
    month, >= 5.000 OMR higher, and also above the average of up to 3 earlier months (filters one-off dips)."""
    if h.n < 2:
        return []
    last, prev = h.months[-1], h.months[-2]
    earlier = h.months[-4:-1]
    out = []
    for key, amt in last.categories.items():
        p = prev.categories.get(key, 0)
        if p <= 0 or amt - p < EXPENSE_MIN_ABS or (amt - p) * 100 < p * threshold_pct:
            continue
        avg = sum(m.categories.get(key, 0) for m in earlier) // len(earlier)
        if amt <= avg:
            continue
        ar, en = h.category_names.get(key, (key, key))
        months_with = sum(1 for m in earlier if m.categories.get(key))
        out.append(Finding(
            "expense_category_rise", "risk", "warning", last.month,
            {"category_key": key, "category_ar": ar, "category_en": en, "month": last.month, "amount_baisa": amt,
             "previous_month": prev.month, "previous_baisa": p, "increase_pct": str(_gpct(amt, p)),
             "earlier_average_baisa": avg, "earlier_months": len(earlier), "threshold_pct": threshold_pct},
            "medium" if months_with >= 3 else "low",
            "three_months_history" if months_with >= 3 else "short_history",
            "review_category", "/app/transactions?type=expense",
            subject_key=key, impact={"amount_baisa": amt - p, "basis": "monthly_if_continues"}))
    return out


def detect_margin_squeeze(h: History) -> list[Finding]:
    """Needs 2 complete months with revenue. Revenue up >= 5% and net margin down >= 5 points."""
    if h.n < 2:
        return []
    last, prev = h.months[-1], h.months[-2]
    if prev.revenue <= 0 or last.revenue <= 0 or prev.expenses <= 0:
        return []
    rg = _gpct(last.revenue, prev.revenue)
    m1, m0 = D(last.net_profit) * 100 / last.revenue, D(prev.net_profit) * 100 / prev.revenue
    if rg < 5 or m0 - m1 < 5:
        return []
    eg = _gpct(last.expenses, prev.expenses)
    lost = int(((m0 - m1) * last.revenue / 100).quantize(D(1), ROUND_HALF_UP))
    q = lambda v: str(v.quantize(D("0.1"), ROUND_HALF_UP))  # noqa: E731
    return [Finding("margin_squeeze", "risk", "warning", last.month,
                    {"month": last.month, "revenue_baisa": last.revenue, "previous_revenue_baisa": prev.revenue,
                     "revenue_growth_pct": str(rg), "expenses_baisa": last.expenses, "previous_expenses_baisa": prev.expenses,
                     "expenses_growth_pct": str(eg), "margin_pct": q(m1), "previous_margin_pct": q(m0)},
                    "medium", "one_month_comparison", "review_pricing", "/app/pricing",
                    impact={"amount_baisa": lost, "basis": "profit_vs_previous_margin"})]


def detect_revenue(h: History) -> list[Finding]:
    out: list[Finding] = []
    if h.n >= 4:
        last = h.months[-1]
        prev3 = h.months[-4:-1]
        if all(m.revenue > 0 for m in prev3):
            avg = sum(m.revenue for m in prev3) // 3
            if last.revenue * 100 <= avg * 80:
                out.append(Finding("revenue_drop", "risk", "warning", last.month,
                                   {"month": last.month, "revenue_baisa": last.revenue, "average_baisa": avg,
                                    "drop_pct": str(-_gpct(last.revenue, avg)), "months": 3},
                                   "medium", "three_months_average", "ask_assistant", "/app/assistant",
                                   impact={"amount_baisa": avg - last.revenue, "basis": "revenue_vs_average"}))
    if h.n >= 7:
        last = h.months[-1]
        past = [m.revenue for m in h.months[-13:-1]]
        med = statistics.median(past)
        mad = statistics.median([abs(v - med) for v in past])
        if mad > 0:
            z = D("0.6745") * D(last.revenue - med) / D(mad)
            dropped = any(f.code == "revenue_drop" for f in out)
            if abs(z) > ROBUST_Z and not (z < 0 and dropped):
                out.append(Finding("revenue_anomaly", "anomaly", "info" if z > 0 else "warning", last.month,
                                   {"month": last.month, "revenue_baisa": last.revenue, "median_baisa": int(med),
                                    "robust_z": str(z.quantize(D("0.1"), ROUND_HALF_UP)), "history": len(past),
                                    "direction": "up" if z > 0 else "down"},
                                   "medium", "robust_z_score", "review_transactions", "/app/transactions"))
    return out


def detect_receivables(total: int, overdue: int, days: int, top: list[dict], period: str) -> list[Finding]:
    if overdue <= 0:
        return []
    sev = "serious" if total > 0 and overdue * 2 >= total else "warning"
    return [Finding("uncollected_receivables", "risk", sev, period,
                    {"receivables_baisa": total, "overdue_baisa": overdue, "days": days, "top": top},
                    "high", "ledger_balances", "collect", "/app/parties",
                    impact={"amount_baisa": overdue, "basis": "cash_if_collected"})]


def detect_cash(fc: dict, period: str, settings: MonitorSettings, cash_now: int) -> list[Finding]:
    out = []
    cash = fc.get("cash", {})
    if cash.get("status") not in (None, "insufficient") and cash.get("shortfall") in ("likely", "possible"):
        likely = cash["shortfall"] == "likely"
        month = cash["shortfall_month"]
        p = next(x for x in cash["path"] if x["month"] == month)
        out.append(Finding(
            "cash_shortfall", "risk", "critical" if likely and cash["path"].index(p) == 0 else "serious" if likely
            else "warning", period,
            {"shortfall": cash["shortfall"], "month": month, "projected_baisa": p["balance"] if likely else p["pessimistic"],
             "cash_now_baisa": cash_now, "threshold_baisa": cash["threshold_baisa"], "months_used": fc["months_used"],
             "method_in": fc["cash_in"]["method"], "method_out": fc["cash_out"]["method"],
             "funding_need_baisa": cash["funding_need_baisa"],
             "funding_need_pessimistic_baisa": cash["funding_need_pessimistic_baisa"]},
            ("medium" if fc["sufficiency"] in ("adequate", "seasonal") else "low") if likely else "low",
            "forecast_" + fc["sufficiency"], "cash_plan", "/app/cashflow",
            impact={"amount_baisa": cash["funding_need_baisa"] if likely else cash["funding_need_pessimistic_baisa"],
                    "basis": "funding_need" if likely else "funding_need_pessimistic"}))
    if settings.low_cash_baisa > 0 and cash_now < settings.low_cash_baisa:
        out.append(Finding("low_cash", "risk", "serious", period,
                           {"cash_baisa": cash_now, "threshold_baisa": settings.low_cash_baisa},
                           "high", "ledger_balances", "cash_plan", "/app/cashflow",
                           impact={"amount_baisa": settings.low_cash_baisa - cash_now, "basis": "gap_to_threshold"}))
    return out


def detect_products(stats: list, catalog: list[Product], months: int, period: str, week: str) -> list[Finding]:
    out: list[Finding] = []
    costed = [s for s in stats if s.product_id and s.revenue_baisa > 0 and s.cost_baisa > 0]
    total_rev = sum(s.revenue_baisa for s in costed)
    if len(costed) >= 2 and total_rev > 0:
        for s in costed:
            others = [o for o in costed if o is not s]
            o_rev = sum(o.revenue_baisa for o in others)
            o_prof = sum(o.profit_baisa for o in others)
            if o_rev <= 0 or s.margin_pct is None:
                continue
            avg = D(o_prof) * 100 / o_rev
            share = D(s.revenue_baisa) * 100 / total_rev
            if D(str(s.margin_pct)) >= avg + 10 and share >= 10:
                cat = next((p for p in catalog if p.id == s.product_id), None)
                unit = (cat.price_baisa - cat.unit_cost_baisa) if cat and cat.price_baisa and cat.unit_cost_baisa else None
                out.append(Finding("high_margin_product", "opportunity", "info", period,
                                   {"name": s.name, "product_id": str(s.product_id), "margin_pct": str(s.margin_pct),
                                    "average_margin_pct": str(avg.quantize(D("0.1"), ROUND_HALF_UP)),
                                    "revenue_baisa": s.revenue_baisa, "profit_baisa": s.profit_baisa,
                                    "revenue_share_pct": str(share.quantize(D("0.1"), ROUND_HALF_UP)), "months": months,
                                    "unit_profit_baisa": unit},
                                   "medium", "recorded_costs", "view_product", f"/app/products/{s.product_id}",
                                   subject_key=str(s.product_id),
                                   impact={"amount_baisa": unit, "basis": "profit_per_extra_unit"} if unit and unit > 0
                                   else None))
    for p in catalog:
        if p.kind == "product" and p.price_baisa > 0 and p.unit_cost_baisa > 0 and p.unit_cost_baisa >= p.price_baisa:
            out.append(Finding("price_below_cost", "risk", "serious", week,
                               {"name": p.name, "product_id": str(p.id), "price_baisa": p.price_baisa,
                                "unit_cost_baisa": p.unit_cost_baisa},
                               "high", "catalog_values", "review_pricing", f"/app/pricing?product={p.id}",
                               subject_key=str(p.id),
                               impact={"amount_baisa": p.unit_cost_baisa - p.price_baisa, "basis": "loss_per_unit"}))
    return out


def detect_missing_costs(h: History, period: str) -> list[Finding]:
    ps = sum(m.product_sales for m in h.months[-3:])
    wc = sum(m.sales_without_cost for m in h.months[-3:])
    if ps <= 0 or wc * 100 < ps * 20:
        return []
    return [Finding("missing_costs", "info", "info", period, {"share_pct": str(pct(wc, ps)), "amount_baisa": wc},
                    "high", "ledger_values", "add_costs", "/app/products")]


async def detect_expense_anomalies(ctx: Ctx, today: date) -> list[Finding]:
    """Expenses of the last 30 days far above their category's usual amount: robust z-score (median/MAD) > 3.5,
    at least 2x the median and 5.000 OMR above it, with >= 5 earlier expenses in that category (last 365 days)."""
    rows = (await ctx.db.execute(
        select(Transaction.id, Transaction.seq, Transaction.txn_date, Transaction.total_baisa, Transaction.category_id,
               Category.name_ar, Category.name_en)
        .outerjoin(Category, Category.id == Transaction.category_id)
        .where(Transaction.business_id == ctx.business_id, Transaction.type == "expense",
               Transaction.status == "confirmed", Transaction.txn_date >= today - timedelta(days=395))
        .order_by(Transaction.txn_date, Transaction.seq))).all()
    out = []
    for r in rows:
        if r.txn_date < today - timedelta(days=30):
            continue
        hist = [x.total_baisa for x in rows if x.category_id == r.category_id and x.id != r.id
                and r.txn_date - timedelta(days=365) <= x.txn_date <= r.txn_date and (x.txn_date, x.seq) < (r.txn_date, r.seq)]
        if len(hist) < ANOMALY_MIN_HISTORY:
            continue
        med = statistics.median(hist)
        mad = statistics.median([abs(v - med) for v in hist])
        x = r.total_baisa
        if x < 2 * med or x - med < EXPENSE_MIN_ABS:
            continue
        z = D("0.6745") * D(x - med) / D(mad) if mad else D(999)
        if z <= ROBUST_Z:
            continue
        out.append(Finding("expense_anomaly", "anomaly", "warning", r.txn_date.isoformat()[:7],
                           {"transaction_id": str(r.id), "seq": r.seq, "date": r.txn_date.isoformat(), "amount_baisa": x,
                            "category_ar": r.name_ar or "بدون تصنيف", "category_en": r.name_en or "Uncategorised",
                            "median_baisa": int(med), "history": len(hist),
                            "robust_z": str(z.quantize(D("0.1"), ROUND_HALF_UP)) if mad else None},
                           "medium", "robust_z_score", "view_transaction", f"/app/transactions/{r.id}",
                           subject_key=str(r.id), impact={"amount_baisa": int(x - med), "basis": "above_median"}))
    return out


async def detect_inactivity(ctx: Ctx, today: date, period: str) -> list[Finding]:
    last = (await ctx.db.execute(select(Transaction.txn_date).where(
        Transaction.business_id == ctx.business_id, Transaction.status == "confirmed")
        .order_by(Transaction.txn_date.desc()).limit(1))).scalar_one_or_none()
    if last is None or (today - last).days < 14:
        return []
    return [Finding("no_recent_records", "info", "info", period, {"last_date": last.isoformat(), "days": (today - last).days},
                    "high", "ledger_values", "record", "/app/assistant")]


# ---------------------------------------------------------------------------------------------- run
async def _top_debtors(ctx: Ctx, today: date, days: int) -> list[dict]:
    rows = (await ctx.db.execute(
        select(Party.name, func.sum(OpenItem.outstanding_baisa), func.min(Transaction.txn_date))
        .join(Party, Party.id == OpenItem.party_id).join(Transaction, Transaction.id == OpenItem.transaction_id)
        .where(OpenItem.business_id == ctx.business_id, OpenItem.direction == "receivable",
               OpenItem.status.in_(("open", "partial")), Transaction.txn_date < today - timedelta(days=days))
        .group_by(Party.name).order_by(func.sum(OpenItem.outstanding_baisa).desc()).limit(3))).all()
    return [{"name": n, "amount_baisa": int(a), "oldest_days": (today - d).days} for n, a, d in rows]


async def analyse(ctx: Ctx, today: date | None = None) -> tuple[list[Finding], set[str]]:
    """Run all detectors. Returns (findings, evaluated state codes)."""
    t = today or today_muscat()
    st = await service.get_settings(ctx)
    h = await build_history(ctx, t)
    week = week_key(t)
    findings: list[Finding] = []
    evaluated: set[str] = set(STATE_CODES)
    catalog = list((await ctx.db.execute(select(Product).where(
        Product.business_id == ctx.business_id, Product.archived_at.is_(None)))).scalars())
    if not h.months and h.current.transactions == 0:
        # No records yet: only the catalog check applies (a price below the recorded cost is visible before any sale).
        return detect_products([], catalog, 0, week, week), evaluated
    findings += detect_expense_rise(h, st.expense_increase_pct)
    findings += detect_margin_squeeze(h)
    findings += detect_revenue(h)
    total, overdue = await service.overdue_receivables(ctx, t, st.receivable_days)
    findings += detect_receivables(total, overdue, st.receivable_days, await _top_debtors(ctx, t, st.receivable_days), week)
    fc = await service.forecast_overview(ctx, 3, t, h)
    findings += detect_cash(fc, week, st, fc["cash_balance_baisa"])
    if h.months:
        f0 = date(int(h.months[-min(3, h.n)].month[:4]), int(h.months[-min(3, h.n)].month[5:7]), 1)
        stats = await product_stats(ctx, f0, month_end(h.months[-1].month))
    else:
        stats = []
    findings += detect_products(stats, catalog, min(3, h.n), h.months[-1].month if h.months else week, week)
    findings += detect_missing_costs(h, week)
    findings += await detect_expense_anomalies(ctx, t)
    findings += await detect_inactivity(ctx, t, week)
    return findings, evaluated


async def weekly_summary(ctx: Ctx, today: date) -> Finding:
    """Previous full week (Sunday-Saturday, Oman) vs the week before it."""
    end = today - timedelta(days=(today.weekday() - 5) % 7 or 7)    # last Saturday strictly before today
    start = end - timedelta(days=6)
    cur, prev = profit_and_loss(await balances(ctx, start, end)), profit_and_loss(
        await balances(ctx, start - timedelta(days=7), end - timedelta(days=7)))
    ((ci, co),) = await cash_flow(ctx, start, end) or [(0, 0)]
    open_recs = len((await ctx.db.execute(select(Recommendation.id).where(
        Recommendation.business_id == ctx.business_id, Recommendation.status.in_(("new", "seen")),
        Recommendation.kind.in_(("risk", "anomaly"))))).all())
    return Finding("weekly_summary", "summary", "info", start.isoformat(),
                   {"from": start.isoformat(), "to": end.isoformat(), "revenue_baisa": cur.total_revenue,
                    "expenses_baisa": cur.cogs + cur.expenses, "net_profit_baisa": cur.net_profit,
                    "cash_in_baisa": int(ci), "cash_out_baisa": int(co), "net_cash_baisa": int(ci) - int(co),
                    "previous_revenue_baisa": prev.total_revenue, "previous_net_profit_baisa": prev.net_profit,
                    "open_recommendations": open_recs},
                   "high", "ledger_values", "insights", "/app/insights")


async def monthly_health(ctx: Ctx, today: date) -> Finding:
    """Health report for the previous complete month, with the change vs the month before."""
    h = await build_history(ctx, today)
    hv = await service.health_overview(ctx, today, h, history_months=2)
    last = h.months[-1] if h.months else None
    prev_score = hv["history"][-2]["score"] if len(hv["history"]) >= 2 else None
    month = last.month if last else (today.replace(day=1) - timedelta(days=1)).isoformat()[:7]
    return Finding("monthly_health", "report", "info", month,
                   {"month": month, "score": hv["score"], "status": hv["status"], "previous_score": prev_score,
                    "components": {c["code"]: c["score"] for c in hv["components"]},
                    "revenue_baisa": last.revenue if last else 0, "net_profit_baisa": last.net_profit if last else 0,
                    "reasons": hv["reasons"]},
                   "high" if hv["status"] == "ok" else "low", "health_" + hv["status"], "insights", "/app/insights")


async def persist(ctx: Ctx, findings: list[Finding], evaluated: set[str], source: str = "scheduled") -> dict:
    """Upsert findings (dedupe on business+code+subject+period), skip ones the user dismissed in the last 30 days,
    resolve state-based recommendations that no longer apply, and notify members."""
    db, bid = ctx.db, ctx.business_id
    now = datetime.now(UTC)
    st = await service.get_settings(ctx)
    created, updated, resolved = 0, 0, 0
    fired = {(f.code, f.subject_key) for f in findings}
    new_recs: list[Recommendation] = []
    for f in findings:
        f.text = render(f)
        existing = (await db.execute(select(Recommendation).where(
            Recommendation.business_id == bid, Recommendation.code == f.code, Recommendation.subject_key == f.subject_key,
            Recommendation.period_key == f.period_key))).scalar_one_or_none()
        if existing is not None:
            if existing.status == "resolved":       # the condition came back within the same period: reopen it
                existing.status, existing.status_changed_at = "new", now
            if existing.status in ("new", "seen"):
                existing.evidence, existing.text, existing.impact = f.evidence, f.text, f.impact
                existing.severity, existing.confidence, existing.confidence_reason = f.severity, f.confidence, f.confidence_reason
                updated += 1
            continue
        dismissed = (await db.execute(select(Recommendation.id).where(
            Recommendation.business_id == bid, Recommendation.code == f.code, Recommendation.subject_key == f.subject_key,
            Recommendation.status == "dismissed", Recommendation.status_changed_at >= now - timedelta(days=30)))).first()
        if dismissed:
            continue
        # a newer period supersedes an older active one of the same state code/subject
        if f.code in STATE_CODES:
            for old in (await db.execute(select(Recommendation).where(
                    Recommendation.business_id == bid, Recommendation.code == f.code,
                    Recommendation.subject_key == f.subject_key, Recommendation.status.in_(("new", "seen"))))).scalars():
                old.status, old.status_changed_at = "resolved", now
        r = Recommendation(id=uuid.uuid4(), business_id=bid, code=f.code, kind=f.kind, severity=f.severity,
                           subject_key=f.subject_key, period_key=f.period_key, text=f.text, evidence=f.evidence,
                           impact=f.impact, confidence=f.confidence, confidence_reason=f.confidence_reason,
                           action={"code": f.action_code, "link": f.link}, status="new", source=source)
        db.add(r)
        new_recs.append(r)
        created += 1
    for old in (await db.execute(select(Recommendation).where(
            Recommendation.business_id == bid, Recommendation.code.in_(list(evaluated)),
            Recommendation.status.in_(("new", "seen"))))).scalars():
        if (old.code, old.subject_key) not in fired:
            old.status, old.status_changed_at = "resolved", now
            resolved += 1
    await db.flush()
    notified = await notify(ctx, new_recs, st)
    st.last_run_at = now
    return {"created": created, "updated": updated, "resolved": resolved, "notified": notified}


async def notify(ctx: Ctx, recs: list[Recommendation], st: MonitorSettings) -> int:
    members = [u for (u,) in (await ctx.db.execute(select(BusinessMember.user_id).where(
        BusinessMember.business_id == ctx.business_id))).all()]
    n = 0
    for r in recs:
        if r.kind not in ("summary", "report") and SEV_RANK[r.severity] < SEV_RANK[st.notify_min_severity]:
            continue
        for uid in members:
            ctx.db.add(Notification(id=uuid.uuid4(), business_id=ctx.business_id, user_id=uid, recommendation_id=r.id,
                                    type=r.kind, severity=r.severity,
                                    title={"ar": r.text["ar"]["title"], "en": r.text["en"]["title"]},
                                    link=f"/app/insights?rec={r.id}"))
            n += 1
    await ctx.db.flush()
    return n


async def run_monitor(ctx: Ctx, today: date | None = None, source: str = "scheduled") -> dict:
    t = today or today_muscat()
    findings, evaluated = await analyse(ctx, t)
    return await persist(ctx, findings, evaluated, source)


async def run_weekly(ctx: Ctx, today: date) -> dict:
    st = await service.get_settings(ctx)
    if not st.weekly_summary:
        return {"skipped": "disabled"}
    return await persist(ctx, [await weekly_summary(ctx, today)], set())


async def run_monthly(ctx: Ctx, today: date) -> dict:
    st = await service.get_settings(ctx)
    if not st.monthly_report:
        return {"skipped": "disabled"}
    return await persist(ctx, [await monthly_health(ctx, today)], set())

