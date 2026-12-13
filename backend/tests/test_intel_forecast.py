"""Forecasting engine: pure functions checked against hand-computed reference values."""

from decimal import Decimal as D

import pytest

from app.intel import forecast as F


def ds(*v):
    return [D(x) for x in v]


# ------------------------------------------------------------------------------------------- methods
def test_moving_average_and_naive():
    assert F.moving_average(ds(10, 20, 30, 40), 2) == [D(30), D(30)]          # (20+30+40)/3
    assert F.naive(ds(5, 7), 3) == [D(7)] * 3


def test_ses_reference_values():
    # level 10 -> 10 + 0.5*(20-10) = 15 -> 15 + 0.5*(30-15) = 22.5
    assert F.ses(ds(10, 20, 30), 1, D("0.5")) == [D("22.5")]
    assert F.ses_alpha(ds(7, 7, 7, 7)) == D("0.1")      # every alpha has SSE 0: ties -> smallest
    assert F.ses_alpha(ds(10, 20, 30, 40, 50)) == D("0.9")   # a steady rise is tracked best by the largest alpha


def test_holt_damped_is_damped():
    f = F.holt_damped(ds(10, 20, 30, 40, 50, 60), 4)
    steps = [b - a for a, b in zip([D(60)] + f, f, strict=False)]
    assert all(s > 0 for s in steps)                          # still rising
    assert all(b < a for a, b in zip(steps, steps[1:], strict=False))   # by smaller and smaller steps (phi = 0.9)


def test_seasonal_methods_reproduce_a_perfect_season():
    season = [100, 100, 120, 150, 100, 90, 80, 80, 100, 110, 130, 200]
    y = ds(*(season * 3))
    assert F.seasonal_naive(y, 12) == ds(*season)
    assert [round(v) for v in F.ses_seasonal(y, 12)] == season


# ------------------------------------------------------------------------------------------- evaluation
def test_backtest_reference_metrics():
    b = F.backtest(ds(10, 20, 30, 40, 50, 60), F.METHODS[0], 3)    # naive
    # predictions 30, 40, 50 for actuals 40, 50, 60 -> errors 10, 10, 10
    assert (b.points, b.mae, b.rmse, b.wape_pct) == (3, D(10), D(10), D("20.0"))   # 30 / 150 = 20%


def test_sufficiency_levels_and_horizon_cap():
    assert [F.sufficiency(n) for n in (0, 2, 3, 5, 6, 23, 24)] == [
        "insufficient", "insufficient", "limited", "limited", "adequate", "adequate", "seasonal"]
    assert [F.max_horizon(n) for n in (3, 6, 11, 30)] == [1, 3, 5, 12]


def test_insufficient_history_gives_no_forecast_and_no_accuracy():
    f = F.forecast_series([1000, 2000], 6)
    assert (f.status, f.points, f.evaluation, f.method, f.horizon, f.horizon_capped) == (
        "insufficient", [], None, None, 0, False)


def test_limited_history_forecasts_without_accuracy_metrics():
    f = F.forecast_series([1000, 1100, 1200, 1300], 6)
    assert f.status == "limited" and f.method == "ses" and f.evaluation is None     # no backtest = no accuracy claim
    assert f.interval_basis == "in_sample_rmse" and f.horizon == 2 and f.horizon_capped
    assert len(f.points) == 2


def test_adequate_history_reports_backtest_and_candidates():
    f = F.forecast_series([1000 + 100 * i for i in range(12)], 6)
    assert f.status == "adequate" and f.horizon == 6 and not f.horizon_capped
    assert f.evaluation["backtest_points"] == 6 and f.evaluation["selection_bias_note"] is True
    assert {c["method"] for c in f.candidates} == {"naive", "moving_average_3", "ses", "holt_damped"}
    best = min(f.candidates, key=lambda c: c["mae_baisa"])
    assert best["mae_baisa"] == f.evaluation["mae_baisa"]
    assert f.method == "holt_damped"          # the trend method wins on a trending series


def test_seasonal_method_selected_with_enough_years():
    season = [100, 100, 120, 150, 100, 90, 80, 80, 100, 110, 130, 200]
    f = F.forecast_series([v * 1000 for v in season * 3], 12)
    assert f.status == "seasonal" and f.method in ("seasonal_naive", "ses_seasonal")
    assert f.evaluation["mae_baisa"] == 0


def test_intervals_widen_with_sqrt_horizon_and_stay_non_negative():
    flat = F.forecast_series([500] * 8, 3)
    assert all(p["low"] == p["value"] == p["high"] == 500 for p in flat.points)   # no error -> no width
    f = F.forecast_series([1000, 3000, 1000, 3000, 1000, 3000, 1000, 3000, 1000, 3000], 4)
    w1 = f.points[0]["high"] - f.points[0]["value"]
    w4 = f.points[3]["high"] - f.points[3]["value"]
    assert abs(w4 - 2 * w1) <= 2                 # sqrt(4) = 2 (rounding to the baisa)
    assert all(p["low"] >= 0 for p in f.points)    # revenue cannot be negative
    neg = F.forecast_series([-1000, -2000, -1500, -1800], 2, non_negative=False)
    assert neg.points[0]["value"] < 0


def test_combine_difference_reference():
    a = F.SeriesForecast("adequate", 6, 1, False, points=[{"value": 1000, "low": 700, "high": 1300}])
    b = F.SeriesForecast("adequate", 6, 1, False, points=[{"value": 600, "low": 200, "high": 1000}])
    # half widths 300 and 400 -> sqrt(300^2 + 400^2) = 500
    assert F.combine_difference(a, b) == [{"value": 400, "low": -100, "high": 900}]


def test_cash_projection_reference():
    i = F.SeriesForecast("adequate", 6, 4, False, points=[{"value": 500, "low": 400, "high": 600}] * 4)
    o = F.SeriesForecast("adequate", 6, 4, False, points=[{"value": 800, "low": 700, "high": 900}] * 4)
    p = F.cash_projection(1000, i, o, D("0.5"))
    # month 0: half the month remains: 1000 + 0.5 * (500 - 800) = 850; u = sqrt(0.25 * (100^2 + 100^2)) = 70.7
    assert [x["balance"] for x in p["path"]] == [850, 550, 250, -50]
    assert [x["pessimistic"] for x in p["path"]] == [779, 392, 38, -305]
    assert (p["shortfall"], p["shortfall_month_index"], p["funding_need_baisa"], p["funding_need_pessimistic_baisa"]) == (
        "likely", 3, 50, 305)
    safe = F.cash_projection(10_000, i, o, D(1))
    assert safe["shortfall"] == "none" and safe["funding_need_baisa"] == 0
    # threshold: shortfall measured against the owner's minimum cash
    t = F.cash_projection(1000, i, o, D("0.5"), threshold=600)
    assert t["shortfall"] == "likely" and t["shortfall_month_index"] == 1 and t["funding_need_baisa"] == 650


def test_seasonal_profile_requires_a_full_year_and_marks_single_year():
    months = [f"2026-{m:02d}" for m in range(1, 13)]
    assert F.seasonal_profile(months[:11], [100] * 11)["status"] == "insufficient"
    once = F.seasonal_profile(months, [100] * 11 + [200])
    assert once["status"] == "observed_once" and once["peak_months"] == [12]
    assert next(x for x in once["indices"] if x["month"] == 12)["index_pct"] == "184.6"    # 200 / (1300/12)
    two = F.seasonal_profile([f"{y}-{m:02d}" for y in (2025, 2026) for m in range(1, 13)], ([100] * 11 + [200]) * 2)
    assert two["status"] == "confirmed" and two["peak_months"] == [12]
    assert next(x for x in two["indices"] if x["month"] == 12)["consistent"] is True


def test_machine_learning_is_not_used_without_enough_data():
    assert F.ml_evaluation(11) == {"eligible": False, "used": False, "min_months": 36, "months_available": 11}
    assert F.ml_evaluation(40)["used"] is False      # not implemented: reported honestly


@pytest.mark.parametrize("n", [3, 6, 9, 12, 24])
def test_forecast_is_deterministic(n):
    vals = [1000 + (i * 37) % 300 for i in range(n)]
    assert F.forecast_series(vals, 6).points == F.forecast_series(vals, 6).points
