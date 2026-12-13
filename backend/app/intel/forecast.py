"""Transparent statistical forecasting (Phase 4).

Design rules
* Pure functions over monthly series of integer baisa. Arithmetic is Decimal (no floats), outputs are rounded
  half-up to the baisa. Same input -> same output.
* Only simple, explainable baselines: naive, 3-month moving average, simple exponential smoothing (SES), Holt's
  damped trend, and - with >= 24 months - seasonal naive and seasonally-adjusted SES.
* A method is chosen by a rolling-origin, one-step-ahead backtest on the most recent months (MAE). The SAME
  backtest is reported as the evaluation, so it is slightly optimistic; the UI says so. When there are too few
  months to backtest, no accuracy figure is reported at all (never invented).
* Uncertainty: an approximate 80% interval = 1.2816 x RMSE(one-step errors) x sqrt(h). Not a guarantee.
* Machine-learning models are NOT used: they are only considered from 36 months of history, which no business in
  this system has yet; `ml_evaluation` reports this explicitly.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal

D = Decimal
Z80 = D("1.2816")
MIN_MONTHS = 3            # below this: no forecast
BACKTEST_MIN_MONTHS = 6   # below this: no accuracy metrics
HOLT_MIN_MONTHS = 6
SEASONAL_MIN_MONTHS = 24
ML_MIN_MONTHS = 36
MAX_TEST_POINTS = 6
ALPHAS = [D(i) / 10 for i in range(1, 10)]
HOLT_ALPHAS = [D("0.2"), D("0.4"), D("0.6"), D("0.8")]
HOLT_BETAS = [D("0.1"), D("0.2"), D("0.3")]
PHI = D("0.9")


def r(v: Decimal) -> int:
    return int(v.quantize(D(1), rounding=ROUND_HALF_UP))


# ----------------------------------------------------------------------------------------------- methods
def naive(y: Sequence[Decimal], h: int) -> list[Decimal]:
    return [y[-1]] * h


def moving_average(y: Sequence[Decimal], h: int, k: int = 3) -> list[Decimal]:
    w = y[-k:]
    return [sum(w, D(0)) / len(w)] * h


def _ses_run(y: Sequence[Decimal], alpha: Decimal) -> tuple[Decimal, Decimal]:
    """Returns (final level, sum of squared one-step errors). Level starts at the first observation."""
    level, sse = y[0], D(0)
    for v in y[1:]:
        e = v - level
        sse += e * e
        level = level + alpha * e
    return level, sse


def ses_alpha(y: Sequence[Decimal]) -> Decimal:
    """Smoothing constant from a fixed grid minimising in-sample one-step SSE (ties -> smaller alpha)."""
    best = min(ALPHAS, key=lambda a: (_ses_run(y, a)[1], a))
    return best


def ses(y: Sequence[Decimal], h: int, alpha: Decimal | None = None) -> list[Decimal]:
    a = alpha if alpha is not None else ses_alpha(y)
    return [_ses_run(y, a)[0]] * h


def _holt_run(y: Sequence[Decimal], a: Decimal, b: Decimal, phi: Decimal) -> tuple[Decimal, Decimal, Decimal]:
    level, trend, sse = y[0], y[1] - y[0], D(0)
    for v in y[2:]:
        f = level + phi * trend
        e = v - f
        sse += e * e
        new_level = a * v + (1 - a) * (level + phi * trend)
        trend = b * (new_level - level) + (1 - b) * phi * trend
        level = new_level
    return level, trend, sse


def holt_damped(y: Sequence[Decimal], h: int) -> list[Decimal]:
    a, b = min(((a, b) for a in HOLT_ALPHAS for b in HOLT_BETAS), key=lambda p: (_holt_run(y, p[0], p[1], PHI)[2], p))
    level, trend, _ = _holt_run(y, a, b, PHI)
    out, damp = [], D(0)
    for i in range(1, h + 1):
        damp += PHI ** i
        out.append(level + damp * trend)
    return out


def seasonal_naive(y: Sequence[Decimal], h: int) -> list[Decimal]:
    return [y[len(y) - 12 + (i % 12)] for i in range(h)]


def seasonal_indices(y: Sequence[Decimal]) -> list[Decimal]:
    """Additive seasonal index per position-in-year (0..11, aligned to the END of the series) from complete years:
    average deviation of that month from its year's mean. Needs >= 24 points."""
    years = len(y) // 12
    tail = list(y[len(y) - years * 12:])
    idx = [D(0)] * 12
    for k in range(years):
        block = tail[k * 12:(k + 1) * 12]
        mean = sum(block, D(0)) / 12
        for j in range(12):
            idx[j] += (block[j] - mean) / years
    # rotate so idx[j] belongs to series position len(y)-12+j
    return idx


def ses_seasonal(y: Sequence[Decimal], h: int) -> list[Decimal]:
    idx = seasonal_indices(y)
    n = len(y)
    adj = [v - idx[(i - (n - 12)) % 12] for i, v in enumerate(y)]
    level = ses(adj, 1)[0]
    return [level + idx[i % 12] for i in range(h)]


@dataclass(frozen=True)
class Method:
    code: str
    fn: Callable[[Sequence[Decimal], int], list[Decimal]]
    min_months: int


METHODS = [
    Method("naive", naive, MIN_MONTHS),
    Method("moving_average_3", moving_average, MIN_MONTHS),
    Method("ses", ses, MIN_MONTHS),
    Method("holt_damped", holt_damped, HOLT_MIN_MONTHS),
    Method("seasonal_naive", seasonal_naive, SEASONAL_MIN_MONTHS),
    Method("ses_seasonal", ses_seasonal, SEASONAL_MIN_MONTHS),
]
DEFAULT_METHOD = "ses"   # used when there is too little history to backtest


# ----------------------------------------------------------------------------------------------- evaluation
@dataclass
class Backtest:
    method: str
    points: int
    mae: Decimal
    rmse: Decimal
    wape_pct: Decimal | None
    errors: list[Decimal] = field(default_factory=list)


def backtest(y: Sequence[Decimal], method: Method, test_points: int) -> Backtest:
    """Rolling origin: for each of the last `test_points` months, fit on everything before it, predict it."""
    n = len(y)
    errs, actual_abs = [], D(0)
    for o in range(n - test_points, n):
        pred = method.fn(y[:o], 1)[0]
        errs.append(y[o] - pred)
        actual_abs += abs(y[o])
    mae = sum((abs(e) for e in errs), D(0)) / len(errs)
    rmse = (sum((e * e for e in errs), D(0)) / len(errs)).sqrt()
    wape = (sum((abs(e) for e in errs), D(0)) * 100 / actual_abs).quantize(D("0.1"), ROUND_HALF_UP) if actual_abs else None
    return Backtest(method.code, len(errs), mae, rmse, wape, errs)


def sufficiency(n: int) -> str:
    if n < MIN_MONTHS:
        return "insufficient"
    if n < BACKTEST_MIN_MONTHS:
        return "limited"
    if n < SEASONAL_MIN_MONTHS:
        return "adequate"
    return "seasonal"


def max_horizon(n: int) -> int:
    """Never forecast further ahead than half the observed history (and at most 12 months)."""
    return max(1, min(12, n // 2))


# ----------------------------------------------------------------------------------------------- forecast
@dataclass
class SeriesForecast:
    status: str                      # insufficient | limited | adequate | seasonal
    months_used: int
    horizon: int
    horizon_capped: bool
    method: str | None = None
    points: list[dict] = field(default_factory=list)   # {"value", "low", "high"} in baisa
    evaluation: dict | None = None
    candidates: list[dict] = field(default_factory=list)
    interval_basis: str | None = None                  # backtest_rmse | in_sample_rmse
    rmse_baisa: int | None = None


def _in_sample_rmse(y: Sequence[Decimal], method: Method) -> Decimal:
    errs = [y[o] - method.fn(y[:o], 1)[0] for o in range(2, len(y))] or [y[-1] - y[0]]
    return (sum((e * e for e in errs), D(0)) / len(errs)).sqrt()


def forecast_series(values: Sequence[int], horizon: int, non_negative: bool = True) -> SeriesForecast:
    y = [D(v) for v in values]
    n = len(y)
    status = sufficiency(n)
    cap = max_horizon(n)
    h = min(horizon, cap)
    out = SeriesForecast(status=status, months_used=n, horizon=h if n >= MIN_MONTHS else 0,
                         horizon_capped=n >= MIN_MONTHS and horizon > cap)
    if status == "insufficient":
        return out
    eligible = [m for m in METHODS if n >= m.min_months]
    if n >= BACKTEST_MIN_MONTHS:
        tp = min(MAX_TEST_POINTS, n - MIN_MONTHS)
        results = [backtest(y, m, tp) for m in eligible
                   if n - tp >= m.min_months or m.code in ("naive", "moving_average_3", "ses")]
        order = [m.code for m in METHODS]
        best = min(results, key=lambda b: (b.mae, order.index(b.method)))
        naive_bt = next(b for b in results if b.method == "naive")
        method = next(m for m in METHODS if m.code == best.method)
        rmse = best.rmse
        out.evaluation = {
            "backtest_points": best.points, "mae_baisa": r(best.mae), "rmse_baisa": r(best.rmse),
            "wape_pct": str(best.wape_pct) if best.wape_pct is not None else None,
            "naive_mae_baisa": r(naive_bt.mae),
            "skill_vs_naive_pct": (str(((1 - best.mae / naive_bt.mae) * 100).quantize(D("0.1"), ROUND_HALF_UP))
                                   if naive_bt.mae else None),
            "selection_bias_note": True,
        }
        out.candidates = [{"method": b.method, "mae_baisa": r(b.mae),
                           "wape_pct": str(b.wape_pct) if b.wape_pct is not None else None} for b in results]
        out.interval_basis = "backtest_rmse"
    else:
        method = next(m for m in METHODS if m.code == DEFAULT_METHOD)
        rmse = _in_sample_rmse(y, method)
        out.interval_basis = "in_sample_rmse"
    out.method = method.code
    out.rmse_baisa = r(rmse)
    for i, v in enumerate(method.fn(y, h), start=1):
        half = Z80 * rmse * D(i).sqrt()
        lo, val, hi = v - half, v, v + half
        if non_negative:
            lo, val, hi = max(lo, D(0)), max(val, D(0)), max(hi, D(0))
        out.points.append({"value": r(val), "low": r(lo), "high": r(hi)})
    return out


def combine_difference(a: SeriesForecast, b: SeriesForecast) -> list[dict]:
    """a - b point by point (e.g. profit = revenue - expenses). Interval assumes independent errors:
    half-width = sqrt(ha^2 + hb^2). Documented approximation."""
    pts = []
    for pa, pb in zip(a.points, b.points, strict=False):
        ha, hb = D(pa["high"] - pa["value"]), D(pb["high"] - pb["value"])
        half = (ha * ha + hb * hb).sqrt()
        v = D(pa["value"] - pb["value"])
        pts.append({"value": r(v), "low": r(v - half), "high": r(v + half)})
    return pts


# ----------------------------------------------------------------------------------------------- cash
def cash_projection(cash_now: int, inflow: SeriesForecast, outflow: SeriesForecast, current_month_fraction: Decimal,
                    threshold: int = 0) -> dict:
    """Month-end cash balance path. The first forecast month is the current (partly elapsed) month: only the
    remaining fraction of its forecast flows is added, because today's balance already includes the rest.

    Cautious path = base path minus the combined 80% uncertainty of the cumulative net flows, treating inflow and
    outflow errors as independent: u_k = sqrt(sum_{i<=k} f_i^2 * (hin_i^2 + hout_i^2)), where h are the interval
    half-widths. Shortfall = first month whose month-end balance is below the threshold: 'likely' on the base path,
    'possible' on the cautious path only."""
    h = min(len(inflow.points), len(outflow.points))
    base, var, path = D(cash_now), D(0), []
    for i in range(h):
        frac = current_month_fraction if i == 0 else D(1)
        pi, po = inflow.points[i], outflow.points[i]
        base += frac * (pi["value"] - po["value"])
        hin, hout = D(pi["high"] - pi["value"]), D(po["high"] - po["value"])
        var += frac * frac * (hin * hin + hout * hout)
        path.append({"balance": r(base), "pessimistic": r(base - var.sqrt()), "optimistic": r(base + var.sqrt()),
                     "inflow": pi["value"], "outflow": po["value"]})
    first_base = next((i for i, p in enumerate(path) if p["balance"] < threshold), None)
    first_low = next((i for i, p in enumerate(path) if p["pessimistic"] < threshold), None)
    min_base = min((p["balance"] for p in path), default=cash_now)
    min_low = min((p["pessimistic"] for p in path), default=cash_now)
    return {"path": path, "threshold_baisa": threshold,
            "shortfall": ("likely" if first_base is not None else "possible" if first_low is not None else "none"),
            "shortfall_month_index": first_base if first_base is not None else first_low,
            "funding_need_baisa": max(0, threshold - min_base),
            "funding_need_pessimistic_baisa": max(0, threshold - min_low)}


# ----------------------------------------------------------------------------------------------- seasonality
def seasonal_profile(months: Sequence[str], values: Sequence[int]) -> dict:
    """Calendar-month demand pattern. With >= 24 months: average index per calendar month over complete years,
    marked 'confirmed' only for months above/below the mean in every year. With 12-23 months: what one year
    showed ('observed_once', not a confirmed pattern). Fewer than 12 months: nothing."""
    n = len(values)
    if n < 12:
        return {"status": "insufficient", "months_used": n}
    tail_m, tail_v = list(months[-(n // 12) * 12:]), [D(v) for v in values[-(n // 12) * 12:]]
    years = len(tail_v) // 12
    by_cal: dict[int, list[Decimal]] = {}
    for k in range(years):
        block_v = tail_v[k * 12:(k + 1) * 12]
        mean = sum(block_v, D(0)) / 12
        for j in range(12):
            cal = int(tail_m[k * 12 + j][5:7])
            by_cal.setdefault(cal, []).append((block_v[j] / mean * 100) if mean else D(100))
    rows = []
    for cal in sorted(by_cal):
        idx = by_cal[cal]
        avg = sum(idx, D(0)) / len(idx)
        consistent = years >= 2 and (all(v > 100 for v in idx) or all(v < 100 for v in idx))
        rows.append({"month": cal, "index_pct": str(avg.quantize(D("0.1"), ROUND_HALF_UP)), "consistent": consistent})
    high = [x["month"] for x in rows if D(x["index_pct"]) >= 120 and (years == 1 or x["consistent"])]
    low = [x["month"] for x in rows if D(x["index_pct"]) <= 80 and (years == 1 or x["consistent"])]
    return {"status": "confirmed" if years >= 2 else "observed_once", "years": years, "months_used": n,
            "indices": rows, "peak_months": high, "low_months": low}


def ml_evaluation(n: int) -> dict:
    return {"eligible": n >= ML_MIN_MONTHS, "used": False, "min_months": ML_MIN_MONTHS, "months_available": n}
