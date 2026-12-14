"""Financial passport snapshot: every figure is computed by code (Decimal / integer baisa) from the business's own
recorded transactions. Nothing here is audited or verified by a third party, and the snapshot says so.

`compute_sections` is pure (unit-tested with hand-computed numbers); `build_snapshot` gathers the inputs.
"""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime
from decimal import ROUND_HALF_UP, Decimal
from statistics import mean, pstdev

from sqlalchemy import select

from app.core.errors import AppError
from app.finance.deps import Ctx
from app.intel.health import health
from app.intel.series import History, Month, build_history, month_end
from app.intel.service import position_at, transactions_total
from app.models import Business, BusinessProfile
from app.models.passport import PASSPORT_SECTIONS

SCHEMA = "dafter.passport.v1"
PERIODS = (6, 12, 24)
MIN_MONTHS = 3
D = Decimal
DATA_BASIS = {
    "code": "self_reported_unaudited",
    "ar": "بيانات مُدخلة ذاتياً من صاحب المشروع في دفتر، ومحسوبة آلياً. ليست قوائم مالية مدققة ولم يتحقق منها دفتر "
          "أو أي طرف ثالث.",
    "en": "Self-reported data entered by the business owner in DAFTER and computed automatically. These are NOT "
          "audited financial statements and have not been verified by DAFTER or any third party.",
}


def pct(num: int | Decimal, den: int | Decimal) -> str | None:
    if not den:
        return None
    return str((D(num) * 100 / D(den)).quantize(D("0.1"), ROUND_HALF_UP))


def q1(v: Decimal) -> str:
    return str(v.quantize(D("0.1"), ROUND_HALF_UP))


def insufficient(n: int) -> AppError:
    return AppError(422, "passport_insufficient_data", f"يلزم {MIN_MONTHS} أشهر مكتملة على الأقل من السجلات لإصدار الجواز "
                    f"(المتوفر: {n})", f"At least {MIN_MONTHS} complete months of records are needed (available: {n})",
                    {"months_available": n, "min_months": MIN_MONTHS})


def compute_sections(ms: list[Month], *, category_names: dict[str, tuple[str, str]], cash_end: int,
                     receivables_end: int, payables_end: int, health_out: dict | None) -> dict:
    """All passport sections except the profile, from complete months `ms` (oldest first)."""
    rev = [m.revenue for m in ms]
    exp = [m.expenses for m in ms]
    net = [m.net_profit for m in ms]
    tr, te, tn = sum(rev), sum(exp), sum(net)
    cogs = sum(m.cogs for m in ms)
    n = len(ms)
    cash_out_avg = D(sum(m.cash_out for m in ms)) / n if n else D(0)

    cats: dict[str, int] = {}
    for m in ms:
        for k, v in m.categories.items():
            cats[k] = cats.get(k, 0) + v
    cat_total = sum(cats.values())
    top = sorted(cats.items(), key=lambda kv: (-kv[1], kv[0]))[:6]

    growth = None
    growth_basis = "need_6_months"
    if n >= 6:
        last3, prev3 = sum(rev[-3:]), sum(rev[-6:-3])
        growth = pct(last3 - prev3, prev3) if prev3 > 0 else None
        growth_basis = "last_3_vs_previous_3_months" if prev3 > 0 else "no_revenue_in_previous_3_months"
    cv = None
    if n >= 3 and mean(rev) > 0:
        cv = q1(D(str(pstdev(rev))) * 100 / D(str(mean(rev))))

    return {
        "revenue": {"monthly": [{"month": m.month, "revenue_baisa": m.revenue} for m in ms],
                    "total_baisa": tr, "average_monthly_baisa": int((D(tr) / n).quantize(D(1), ROUND_HALF_UP)),
                    "highest_month": max(ms, key=lambda m: (m.revenue, m.month)).month,
                    "lowest_month": min(ms, key=lambda m: (m.revenue, m.month)).month},
        "expenses": {"monthly": [{"month": m.month, "expenses_baisa": m.expenses, "cogs_baisa": m.cogs,
                                  "opex_baisa": m.opex} for m in ms],
                     "total_baisa": te, "average_monthly_baisa": int((D(te) / n).quantize(D(1), ROUND_HALF_UP)),
                     "top_categories": [{"key": k, "name_ar": category_names.get(k, (k, k))[0],
                                         "name_en": category_names.get(k, (k, k))[1], "total_baisa": v,
                                         "share_pct": pct(v, cat_total)} for k, v in top],
                     "note": "categories_from_expense_transactions"},
        "profit": {"monthly": [{"month": m.month, "net_profit_baisa": m.net_profit,
                                "margin_pct": pct(m.net_profit, m.revenue)} for m in ms],
                   "total_baisa": tn, "net_margin_pct": pct(tn, tr),
                   "profitable_months": sum(1 for v in net if v > 0), "months": n},
        "cash_flow": {"monthly": [{"month": m.month, "cash_in_baisa": m.cash_in, "cash_out_baisa": m.cash_out,
                                   "net_cash_baisa": m.net_cash} for m in ms],
                      "total_in_baisa": sum(m.cash_in for m in ms), "total_out_baisa": sum(m.cash_out for m in ms),
                      "cash_balance_end_baisa": cash_end},
        "indicators": {"net_margin_pct": pct(tn, tr), "gross_margin_pct": pct(tr - cogs, tr),
                       "expense_ratio_pct": pct(te, tr), "revenue_growth_pct": growth, "revenue_growth_basis": growth_basis,
                       "revenue_volatility_cv_pct": cv,
                       "cash_cover_months": q1(D(cash_end) / cash_out_avg) if cash_out_avg > 0 else None,
                       "receivables_end_baisa": receivables_end, "payables_end_baisa": payables_end,
                       "cash_balance_end_baisa": cash_end},
        "completeness": {"months_in_period": n, "months_with_records": sum(1 for m in ms if m.transactions > 0),
                         "transactions": sum(m.transactions for m in ms),
                         "sales_with_cost_pct": pct(sum(m.product_sales - m.sales_without_cost for m in ms),
                                                    sum(m.product_sales for m in ms)),
                         "record_completeness_score": next((c["score"] for c in (health_out or {}).get("components", [])
                                                            if c["code"] == "record_completeness"), None)},
        "health": None if health_out is None else {
            "status": health_out["status"], "score": health_out.get("score"), "band": health_out.get("band"),
            "reasons": health_out.get("reasons", []), "as_of_month": health_out.get("as_of_month"),
            "components": [{"code": c["code"], "score": c["score"], "available": c["available"]}
                           for c in health_out["components"]],
            "disclaimer": "internal_indicator_not_credit_score"},
    }


async def build_snapshot(ctx: Ctx, months: int, *, passport_id: uuid.UUID, version: int,
                         today: date | None = None) -> dict:
    h: History = await build_history(ctx, today)
    if h.n < MIN_MONTHS:
        raise insufficient(h.n)
    ms = h.months[-months:]
    last = ms[-1].month
    pos = await position_at(ctx, month_end(last))
    hm = h.until(last)
    health_out = health(hm, pos["cash_balance"], pos["receivables"], None,
                        await transactions_total(ctx, month_end(last)))
    b = (await ctx.db.execute(select(Business).where(Business.id == ctx.business_id))).scalar_one()
    prof = (await ctx.db.execute(select(BusinessProfile).where(BusinessProfile.business_id == ctx.business_id))
            ).scalar_one_or_none()
    sections = compute_sections(ms, category_names=h.category_names, cash_end=pos["cash_balance"],
                                receivables_end=pos["receivables"], payables_end=pos["payables"], health_out=health_out)
    sections["profile"] = {
        "name": b.name, "sector": b.category, "wilayat": b.wilayat, "governorate": b.governorate,
        "products_description": prof.products_description if prof else "",
        "payment_methods": list(prof.payment_methods) if prof else [],
        "recording_method": prof.recording_method if prof else None,
        "first_record": h.first_record.isoformat() if h.first_record else None,
        "on_dafter_since": b.created_at.date().isoformat() if b.created_at else None,
    }
    return {
        "schema": SCHEMA, "passport_id": str(passport_id), "version": version, "business_id": str(ctx.business_id),
        "is_demo": ctx.is_demo, "currency": "OMR", "amounts_in": "baisa",
        "period": {"from": ms[0].month + "-01", "to": month_end(last).isoformat(), "months": len(ms),
                   "requested_months": months, "complete_months_only": True},
        "generated_at": datetime.now(UTC).replace(microsecond=0).isoformat(),
        "data_basis": DATA_BASIS,
        "sections": {k: sections[k] for k in PASSPORT_SECTIONS},
    }


def filter_snapshot(snap: dict, sections: list[str], *, grant_id: str | None = None) -> dict:
    """The shared copy: only the selected sections (profile always), plus the period/basis metadata."""
    keep = ["profile"] + [s for s in PASSPORT_SECTIONS if s in sections and s != "profile"]
    out = {k: v for k, v in snap.items() if k != "sections"}
    out["sections"] = {k: snap["sections"][k] for k in keep}
    out["shared_sections"] = keep
    if grant_id:
        out["grant_id"] = grant_id
    return out
