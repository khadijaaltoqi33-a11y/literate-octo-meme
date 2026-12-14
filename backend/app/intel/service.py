"""Assembles forecasts and the health indicator from actual ledger records (Phase 4)."""

from __future__ import annotations

from dataclasses import asdict
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import func, select

from app.finance.calc import position
from app.finance.deps import Ctx
from app.finance.reports import _shift_month, balances
from app.finance.transactions import today_muscat
from app.intel import forecast as F
from app.intel.health import WEIGHTS, health
from app.intel.series import History, build_history, current_month_fraction, month_end, product_monthly_quantities, ym
from app.models import MonitorSettings, OpenItem, Transaction

HORIZONS = (3, 6, 12)
LIMITATIONS = ["statistical_baseline", "past_patterns", "backtest_selection", "interval_approximate",
               "no_external_factors", "cash_includes_owner_flows"]


async def get_settings(ctx: Ctx) -> MonitorSettings:
    s = await ctx.db.get(MonitorSettings, ctx.business_id)
    if s is None:
        s = MonitorSettings(business_id=ctx.business_id, low_cash_baisa=0, expense_increase_pct=25, receivable_days=30,
                            weekly_summary=True, monthly_report=True, notify_min_severity="warning")
        ctx.db.add(s)
        await ctx.db.flush()
    return s


async def position_at(ctx: Ctx, d: date) -> dict:
    return asdict(position(await balances(ctx, None, d)))


async def overdue_receivables(ctx: Ctx, today: date, days: int) -> tuple[int, int]:
    """(open receivables, of which older than `days`) from open items, as of today."""
    q = select(func.coalesce(func.sum(OpenItem.outstanding_baisa), 0)).join(
        Transaction, Transaction.id == OpenItem.transaction_id).where(
        OpenItem.business_id == ctx.business_id, OpenItem.direction == "receivable",
        OpenItem.status.in_(("open", "partial")))
    total = int((await ctx.db.execute(q)).scalar_one())
    old = int((await ctx.db.execute(q.where(Transaction.txn_date < today - timedelta(days=days)))).scalar_one())
    return total, old


async def transactions_total(ctx: Ctx, until: date | None = None) -> int:
    q = select(func.count()).select_from(Transaction).where(
        Transaction.business_id == ctx.business_id, Transaction.status == "confirmed")
    if until is not None:
        q = q.where(Transaction.txn_date <= until)
    return int((await ctx.db.execute(q)).scalar_one())


def _future_months(after: str, h: int) -> list[str]:
    d = date(int(after[:4]), int(after[5:7]), 1)
    return [ym(_shift_month(d, i)) for i in range(1, h + 1)]


def _fc_dict(fc: F.SeriesForecast, labels: list[str]) -> dict:
    return {"status": fc.status, "method": fc.method, "months_used": fc.months_used, "horizon": fc.horizon,
            "horizon_capped": fc.horizon_capped, "evaluation": fc.evaluation, "candidates": fc.candidates,
            "interval_basis": fc.interval_basis,
            "points": [{"month": m, **p} for m, p in zip(labels, fc.points, strict=False)]}


async def forecast_overview(ctx: Ctx, horizon: int = 6, today: date | None = None, h: History | None = None) -> dict:
    t = today or today_muscat()
    h = h or await build_history(ctx, t)
    st = await get_settings(ctx)
    labels = h.labels()
    last = labels[-1] if labels else ym(_shift_month(t.replace(day=1), -1))
    fut = _future_months(last, horizon)
    rev = F.forecast_series(h.series("revenue"), horizon)
    exp = F.forecast_series(h.series("expenses"), horizon)
    cin = F.forecast_series(h.series("cash_in"), horizon)
    cout = F.forecast_series(h.series("cash_out"), horizon)
    pos = await position_at(ctx, t)
    out: dict = {
        "as_of": t.isoformat(), "is_demo": ctx.is_demo, "months_used": h.n, "sufficiency": F.sufficiency(h.n),
        "max_horizon": F.max_horizon(h.n) if h.n >= F.MIN_MONTHS else 0, "requested_horizon": horizon,
        "thresholds": {"min_months": F.MIN_MONTHS, "backtest_min_months": F.BACKTEST_MIN_MONTHS,
                       "seasonal_min_months": F.SEASONAL_MIN_MONTHS, "ml_min_months": F.ML_MIN_MONTHS},
        "history": [m.as_dict() for m in h.months],
        "current_month": {**h.current.as_dict(), "partial": True, "through": t.isoformat()},
        "revenue": _fc_dict(rev, fut), "expenses": _fc_dict(exp, fut),
        "cash_in": _fc_dict(cin, fut), "cash_out": _fc_dict(cout, fut),
        "cash_balance_baisa": pos["cash_balance"], "receivables_baisa": pos["receivables"],
        "payables_baisa": pos["payables"],
        "ml_evaluation": F.ml_evaluation(h.n), "limitations": LIMITATIONS,
    }
    if rev.points and exp.points:
        prof = F.combine_difference(rev, exp)
        out["profit"] = {"status": rev.status, "method": "revenue_minus_expenses",
                         "points": [{"month": m, **p} for m, p in zip(fut, prof, strict=False)]}
    else:
        out["profit"] = {"status": "insufficient", "points": []}
    if cin.points and cout.points:
        # the first forecast month is the one after the last complete month = the current month
        proj = F.cash_projection(pos["cash_balance"], cin, cout, current_month_fraction(t), st.low_cash_baisa)
        for i, p in enumerate(proj["path"]):
            p["month"] = fut[i]
        idx = proj.pop("shortfall_month_index")
        proj["shortfall_month"] = fut[idx] if idx is not None else None
        out["cash"] = {"status": cin.status, **proj}
    else:
        out["cash"] = {"status": "insufficient", "path": []}
    out["seasonality"] = F.seasonal_profile(labels, h.series("revenue"))
    out["products"] = await product_demand(ctx, h, horizon)
    return out


async def product_demand(ctx: Ctx, h: History, horizon: int) -> list[dict]:
    """Per-product demand forecast only when that product sold in >= 4 of the last 6 complete months and the
    business has >= 6 complete months. Otherwise the product is listed with the reason."""
    if not h.months:
        return []
    start = date(int(h.months[0].month[:4]), int(h.months[0].month[5:7]), 1)
    data = await product_monthly_quantities(ctx, start, month_end(h.months[-1].month))
    labels = h.labels()
    fut = _future_months(labels[-1], horizon)
    out = []
    for pid, p in data.items():
        first = min(p["qty"])
        series_m = [m for m in labels if m >= first]
        qty = [p["qty"].get(m, Decimal(0)) for m in series_m]
        active6 = sum(1 for m in labels[-6:] if p["qty"].get(m, 0) > 0)
        row = {"product_id": str(pid), "name": p["name"], "months_with_sales": sum(1 for q in qty if q > 0),
               "last_6_active": active6, "total_qty": str(sum(qty, Decimal(0))),
               "history": [{"month": m, "qty": str(p["qty"].get(m, Decimal(0)))} for m in series_m[-12:]]}
        if h.n < 6 or active6 < 4 or len(series_m) < F.MIN_MONTHS:
            row.update(status="insufficient")
        else:
            fc = F.forecast_series([int(q * 1000) for q in qty], horizon)   # milli-units, integer arithmetic
            ev = fc.evaluation
            if ev:  # the series is in milli-units: report errors as quantities, never as money
                ev = {"backtest_points": ev["backtest_points"], "mae_qty": str(Decimal(ev["mae_baisa"]) / 1000),
                      "rmse_qty": str(Decimal(ev["rmse_baisa"]) / 1000), "wape_pct": ev["wape_pct"],
                      "naive_mae_qty": str(Decimal(ev["naive_mae_baisa"]) / 1000),
                      "skill_vs_naive_pct": ev["skill_vs_naive_pct"], "selection_bias_note": ev["selection_bias_note"]}
            row.update(status=fc.status, method=fc.method, evaluation=ev,
                       points=[{"month": m, "qty": str(Decimal(x["value"]) / 1000), "low": str(Decimal(x["low"]) / 1000),
                                "high": str(Decimal(x["high"]) / 1000)} for m, x in zip(fut, fc.points, strict=False)])
        out.append(row)
    out.sort(key=lambda r: (r["status"] == "insufficient", -Decimal(r["total_qty"])))
    return out


async def health_overview(ctx: Ctx, today: date | None = None, h: History | None = None, history_months: int = 6) -> dict:
    t = today or today_muscat()
    h = h or await build_history(ctx, t)
    st = await get_settings(ctx)
    pos = await position_at(ctx, t)
    recv, old = await overdue_receivables(ctx, t, 60)
    cur = health(h, pos["cash_balance"], pos["receivables"], old if recv else None, await transactions_total(ctx))
    # history: the same formulas "as of" the end of each past month, from ledger balances at that date.
    # Receivable ages are not reconstructed for past dates, so past collection scores use the ratio part only.
    past = []
    for m in ([x.month for x in h.months][-history_months:] if history_months > 0 else []):
        hm = h.until(m)
        p = await position_at(ctx, month_end(m))
        r = health(hm, p["cash_balance"], p["receivables"], None, await transactions_total(ctx, month_end(m)))
        past.append({"month": m, "score": r["score"], "status": r["status"],
                     "components": {c["code"]: c["score"] for c in r["components"]}})
    cur["history"] = past
    cur["is_demo"] = ctx.is_demo
    cur["low_cash_threshold_baisa"] = st.low_cash_baisa
    cur["weights"] = dict(WEIGHTS)
    return cur
