"""Phase 4 intelligence through the HTTP API against real PostgreSQL (RLS on). Scenarios are written relative to
today so that 'last complete month' and 'last 30 days' behave as in production."""

import re
import uuid
from datetime import timedelta

from sqlalchemy import text

from app.ai.tools import REGISTRY
from app.finance.reports import _shift_month
from app.finance.transactions import today_muscat
from app.intel import jobs
from app.intel.monitor import LINK_RE
from tests.conftest import ONBOARDING

TODAY = today_muscat()
M0 = TODAY.replace(day=1)


def month(k: int, day: int = 10) -> str:
    """Day `day` of the month k months before the current one (k=1: last complete month)."""
    return _shift_month(M0, -k).replace(day=day).isoformat()


async def setup(c, email="intel@example.com", name="حلويات التحليل"):
    await c.register(email=email)
    b = (await c.post("/api/v1/businesses", json={**ONBOARDING, "name": name})).json()
    base = f"/api/v1/businesses/{b['id']}"
    cats = {x["key"]: x["id"] for x in (await c.get(f"{base}/categories?kind=expense")).json()}
    return base, cats


async def txn(c, base, **body):
    body.setdefault("idempotency_key", uuid.uuid4().hex)
    body.setdefault("allow_duplicate", True)
    r = await c.post(f"{base}/transactions", json=body)
    assert r.status_code == 201, r.text
    return r.json()["transaction"]


async def steady_business(c, base, cats, months=8, sales="1000", rent="300", packaging="40"):
    await txn(c, base, type="owner_contribution", txn_date=month(months, 1), amount="500", payment_method="cash")
    for k in range(months, 0, -1):
        await txn(c, base, type="other_income", txn_date=month(k, 5), amount=sales, payment_method="cash")
        await txn(c, base, type="expense", txn_date=month(k, 6), amount=rent, category_id=cats["rent"])
        await txn(c, base, type="expense", txn_date=month(k, 7), amount=packaging, category_id=cats["packaging"])


async def recs(c, base, status="active"):
    return (await c.get(f"{base}/intel/recommendations?status={status}")).json()["items"]


def by_code(items, code):
    return [r for r in items if r["code"] == code]


def check_shape(r):
    """Every recommendation carries the 6 required parts."""
    for lang in ("ar", "en"):
        assert all(r["text"][lang][k] for k in ("title", "detected", "why", "action"))
    assert isinstance(r["evidence"], dict) and r["evidence"]
    assert r["confidence"] in ("high", "medium", "low") and r["confidence_reason"]
    assert r["impact"] is None or ("amount_baisa" in r["impact"] and r["impact"]["basis"])
    assert LINK_RE.match(r["action"]["link"])


# ------------------------------------------------------------------------------------------ forecasts
async def test_new_business_gets_no_forecast_and_no_health_score(client):
    base, _ = await setup(client)
    await txn(client, base, type="other_income", txn_date=TODAY.isoformat(), amount="10", payment_method="cash")
    f = (await client.get(f"{base}/intel/forecast?horizon=6")).json()
    assert f["sufficiency"] == "insufficient" and f["months_used"] == 0
    assert f["revenue"]["points"] == [] and f["revenue"]["evaluation"] is None and f["cash"]["path"] == []
    assert f["ml_evaluation"]["used"] is False
    h = (await client.get(f"{base}/intel/health")).json()
    assert h["status"] == "insufficient" and h["score"] is None and "need_3_complete_months" in h["reasons"]
    assert h["disclaimer"] == "internal_indicator_not_credit_score"


async def test_forecast_uses_ledger_history_and_caps_horizon(client):
    base, cats = await setup(client)
    await steady_business(client, base, cats, months=8)
    f = (await client.get(f"{base}/intel/forecast?horizon=12")).json()
    assert f["months_used"] == 8 and f["sufficiency"] == "adequate"
    assert [m["revenue_baisa"] for m in f["history"]] == [1_000_000] * 8           # straight from the ledger
    assert [m["expenses_baisa"] for m in f["history"]] == [340_000] * 8
    assert f["revenue"]["horizon"] == 4 and f["revenue"]["horizon_capped"] is True   # at most half the history
    assert [p["month"] for p in f["revenue"]["points"]] == [_shift_month(M0, i).isoformat()[:7] for i in range(4)]
    assert all(p["value"] == 1_000_000 for p in f["revenue"]["points"])              # flat history -> flat forecast
    ev = f["revenue"]["evaluation"]
    assert ev["backtest_points"] == 5 and ev["mae_baisa"] == 0 and ev["selection_bias_note"]
    assert f["profit"]["points"][0]["value"] == 660_000
    assert f["cash"]["shortfall"] == "none"
    assert (await client.get(f"{base}/intel/forecast?horizon=7")).status_code == 422


async def test_cash_shortfall_is_forecast_with_funding_need(client):
    base, cats = await setup(client)
    await txn(client, base, type="owner_contribution", txn_date=month(7, 1), amount="2000", payment_method="cash")
    for k in range(7, 0, -1):     # 700 in, 1000 out every month: cash falls by 300 a month
        await txn(client, base, type="other_income", txn_date=month(k, 5), amount="700", payment_method="cash")
        await txn(client, base, type="expense", txn_date=month(k, 6), amount="1000", category_id=cats["rent"])
    f = (await client.get(f"{base}/intel/forecast?horizon=3")).json()
    assert f["cash_balance_baisa"] == -100_000 or f["cash_balance_baisa"] == 2_000_000 - 7 * 300_000
    assert f["cash"]["shortfall"] == "likely" and f["cash"]["funding_need_baisa"] > 0
    await client.post(f"{base}/intel/monitor/run")
    sf = by_code(await recs(client, base), "cash_shortfall")
    assert len(sf) == 1 and sf[0]["severity"] in ("serious", "critical")
    check_shape(sf[0])
    assert sf[0]["impact"]["amount_baisa"] == f["cash"]["funding_need_baisa"]


# ------------------------------------------------------------------------------------------ detectors
async def test_detectors_produce_evidence_backed_recommendations(client):
    base, cats = await setup(client)
    await steady_business(client, base, cats, months=4)
    # packaging doubled last month (40 -> 80): the example "مصاريف التغليف ارتفعت"
    await txn(client, base, type="expense", txn_date=month(1, 20), amount="40", category_id=cats["packaging"])
    # a credit sale 45 days ago, still unpaid
    await txn(client, base, type="sale", txn_date=(TODAY - timedelta(days=45)).isoformat(), amount="60",
              paid="0", payment_method="credit", party_name="أم خالد")
    # a product priced below its cost
    p = (await client.post(f"{base}/products", json={"name": "كعك", "price": "1", "unit_cost": "1.200"})).json()
    stats = (await client.post(f"{base}/intel/monitor/run")).json()
    assert stats["created"] >= 3
    items = await recs(client, base)
    for r in items:
        check_shape(r)

    (rise,) = by_code(items, "expense_category_rise")
    e = rise["evidence"]
    assert (e["category_key"], e["amount_baisa"], e["previous_baisa"], e["increase_pct"]) == (
        "packaging", 80_000, 40_000, "100.0")
    assert rise["impact"] == {"amount_baisa": 40_000, "basis": "monthly_if_continues"}
    assert "مصاريف التغليف ارتفعت" in rise["text"]["ar"]["detected"]

    (ar,) = by_code(items, "uncollected_receivables")
    assert ar["evidence"]["overdue_baisa"] == 60_000 and ar["evidence"]["top"][0]["name"] == "أم خالد"
    assert "غير محصلة" in ar["text"]["ar"]["detected"]

    (pb,) = by_code(items, "price_below_cost")
    assert pb["evidence"]["price_baisa"] == 1000 and pb["impact"]["amount_baisa"] == 200
    assert pb["action"]["link"] == f"/app/pricing?product={p['id']}"


async def test_margin_squeeze_and_high_margin_product(client):
    base, cats = await setup(client)
    cheap = (await client.post(f"{base}/products", json={"name": "خبز", "price": "1", "unit_cost": "0.800"})).json()
    rich = (await client.post(f"{base}/products", json={"name": "تورتة", "price": "20", "unit_cost": "6"})).json()
    for k in (3, 2):
        await txn(client, base, type="sale", txn_date=month(k), payment_method="cash",
                  items=[{"product_id": cheap["id"], "quantity": "100"}, {"product_id": rich["id"], "quantity": "5"}])
        await txn(client, base, type="expense", txn_date=month(k, 11), amount="20", category_id=cats["rent"])
    # last month: sales up 10%, but a big new cost line -> margin falls
    await txn(client, base, type="sale", txn_date=month(1), payment_method="cash",
              items=[{"product_id": cheap["id"], "quantity": "120"}, {"product_id": rich["id"], "quantity": "5"}])
    await txn(client, base, type="expense", txn_date=month(1, 11), amount="20", category_id=cats["rent"])
    await txn(client, base, type="expense", txn_date=month(1, 12), amount="60", category_id=cats["marketing"])
    await client.post(f"{base}/intel/monitor/run")
    items = await recs(client, base)
    (sq,) = by_code(items, "margin_squeeze")
    e = sq["evidence"]
    assert e["revenue_baisa"] == 220_000 and e["previous_revenue_baisa"] == 200_000 and e["revenue_growth_pct"] == "10.0"
    # previous: (200 - 110 COGS - 20 rent) / 200 = 35%; last: (220 - 126 - 20 - 60) / 220 = 6.4%
    assert e["previous_margin_pct"] == "35.0" and e["margin_pct"] == "6.4"
    assert "مبيعاتك زادت" in sq["text"]["ar"]["detected"]
    (hm,) = by_code(items, "high_margin_product")
    assert hm["evidence"]["name"] == "تورتة" and hm["evidence"]["margin_pct"] == "70.0"
    assert hm["impact"] == {"amount_baisa": 14_000, "basis": "profit_per_extra_unit"}


async def test_no_misleading_recommendations(client):
    base, cats = await setup(client)
    # one month of data only: no comparisons, no forecasts, no health score
    await txn(client, base, type="other_income", txn_date=month(1), amount="500", payment_method="cash")
    await txn(client, base, type="expense", txn_date=month(1, 11), amount="100", category_id=cats["packaging"])
    await client.post(f"{base}/intel/monitor/run")
    codes = {r["code"] for r in await recs(client, base)}
    assert not codes & {"expense_category_rise", "margin_squeeze", "revenue_drop", "cash_shortfall", "revenue_anomaly"}


async def test_falling_expenses_and_rising_margin_raise_nothing(client):
    base, cats = await setup(client)
    for k, (sales, pack) in zip((3, 2, 1), (("1000", "120"), ("1000", "100"), ("1200", "50")), strict=True):
        await txn(client, base, type="other_income", txn_date=month(k), amount=sales, payment_method="cash")
        await txn(client, base, type="expense", txn_date=month(k, 11), amount=pack, category_id=cats["packaging"])
    await client.post(f"{base}/intel/monitor/run")
    codes = {r["code"] for r in await recs(client, base)}
    assert "expense_category_rise" not in codes and "margin_squeeze" not in codes and "revenue_drop" not in codes


async def test_expense_anomaly_detection(client):
    base, cats = await setup(client)
    for k, amt in zip(range(7, 1, -1), ("5", "6", "5.500", "6.500", "5", "6"), strict=True):
        await txn(client, base, type="expense", txn_date=month(k), amount=amt, category_id=cats["transport"])
    normal = await txn(client, base, type="expense", txn_date=(TODAY - timedelta(days=3)).isoformat(), amount="6.250",
                       category_id=cats["transport"])
    odd = await txn(client, base, type="expense", txn_date=(TODAY - timedelta(days=2)).isoformat(), amount="40",
                    category_id=cats["transport"])
    await client.post(f"{base}/intel/monitor/run")
    an = by_code(await recs(client, base), "expense_anomaly")
    assert [r["evidence"]["transaction_id"] for r in an] == [odd["id"]]
    assert normal["id"] not in {r["subject_key"] for r in an}
    assert an[0]["evidence"]["median_baisa"] == 6000 and an[0]["kind"] == "anomaly"
    assert an[0]["action"]["link"] == f"/app/transactions/{odd['id']}"


async def test_low_cash_threshold_alert(client):
    base, cats = await setup(client)
    await steady_business(client, base, cats, months=3)
    s = (await client.get(f"{base}/intel/settings")).json()
    assert (s["expense_increase_pct"], s["receivable_days"], s["low_cash_baisa"]) == (25, 30, 0)
    bad = await client.put(f"{base}/intel/settings", json={**s, "expense_increase_pct": 1})
    assert bad.status_code == 422
    body = {k: v for k, v in s.items() if k != "last_run_at"} | {"low_cash_baisa": 5_000_000}
    assert (await client.put(f"{base}/intel/settings", json=body)).status_code == 200
    await client.post(f"{base}/intel/monitor/run")
    (low,) = by_code(await recs(client, base), "low_cash")
    assert low["evidence"]["threshold_baisa"] == 5_000_000 and low["severity"] == "serious"


# ------------------------------------------------------------------------------------------ lifecycle
async def test_dedupe_dismiss_feedback_and_auto_resolve(client):
    base, cats = await setup(client)
    await steady_business(client, base, cats, months=3)
    sale = await txn(client, base, type="sale", txn_date=(TODAY - timedelta(days=40)).isoformat(), amount="30",
                     paid="0", payment_method="credit", party_name="أبو سالم")
    first = (await client.post(f"{base}/intel/monitor/run")).json()
    again = (await client.post(f"{base}/intel/monitor/run")).json()
    assert first["created"] >= 1 and again["created"] == 0                      # no duplicates
    (ar,) = by_code(await recs(client, base), "uncollected_receivables")

    fb = await client.post(f"{base}/intel/recommendations/{ar['id']}/feedback",
                           json={"useful": False, "reason": "already_known", "note": "أعرف"})
    assert fb.json()["feedback"] == "not_useful" and fb.json()["feedback_reason"] == "already_known"
    assert (await client.post(f"{base}/intel/recommendations/{ar['id']}/feedback",
                              json={"useful": True, "reason": "bogus"})).status_code == 422
    summary = (await client.get(f"{base}/intel/feedback/summary")).json()
    assert summary["by_code"]["uncollected_receivables"]["not_useful"] == 1

    # collected -> the state-based recommendation resolves itself on the next run
    await txn(client, base, type="customer_payment", txn_date=TODAY.isoformat(), amount="30", payment_method="cash",
              party_id=sale["party_id"])
    await client.post(f"{base}/intel/monitor/run")
    assert not by_code(await recs(client, base), "uncollected_receivables")
    assert by_code(await recs(client, base, "resolved"), "uncollected_receivables")

    # dismissed recommendations are not raised again
    await txn(client, base, type="sale", txn_date=(TODAY - timedelta(days=50)).isoformat(), amount="15",
              paid="0", payment_method="credit", party_name="أبو سالم")
    await client.post(f"{base}/intel/monitor/run")
    (ar2,) = by_code(await recs(client, base), "uncollected_receivables")
    d = await client.post(f"{base}/intel/recommendations/{ar2['id']}/status", json={"status": "dismissed"})
    assert d.json()["status"] == "dismissed"
    await client.post(f"{base}/intel/monitor/run")
    assert not by_code(await recs(client, base), "uncollected_receivables")
    assert by_code(await recs(client, base, "dismissed"), "uncollected_receivables")


async def test_notifications_follow_severity_and_are_private(client, client2):
    base, cats = await setup(client)
    await steady_business(client, base, cats, months=3)
    await txn(client, base, type="sale", txn_date=(TODAY - timedelta(days=40)).isoformat(), amount="30",
              paid="0", payment_method="credit", party_name="أبو سالم")
    await client.post(f"{base}/intel/monitor/run")
    n = (await client.get(f"{base}/intel/notifications")).json()
    assert n["unread"] >= 1 and all(i["severity"] in ("warning", "serious", "critical") for i in n["items"])
    first = n["items"][0]
    assert first["link"].startswith("/app/insights?rec=") and first["title"]["ar"]
    assert (await client.post(f"{base}/intel/notifications/{first['id']}/read")).json()["updated"] == 1
    assert (await client.get(f"{base}/intel/notifications")).json()["unread"] == n["unread"] - 1
    await client.post(f"{base}/intel/notifications/read-all")
    assert (await client.get(f"{base}/intel/notifications")).json()["unread"] == 0

    # another user/business cannot see or touch them
    base2, _ = await setup(client2, email="other@example.com", name="مشروع آخر")
    assert (await client2.get(f"{base}/intel/notifications")).status_code == 404
    assert (await client2.get(f"{base2}/intel/notifications")).json()["items"] == []
    assert (await client2.post(f"{base}/intel/recommendations/{first['recommendation_id']}/status",
                               json={"status": "dismissed"})).status_code == 404


async def test_rls_isolates_intelligence_tables(client, client2, app_engine):
    base, cats = await setup(client)
    await steady_business(client, base, cats, months=3)
    await txn(client, base, type="sale", txn_date=(TODAY - timedelta(days=40)).isoformat(), amount="30",
              paid="0", payment_method="credit", party_name="أبو سالم")
    await client.post(f"{base}/intel/monitor/run")
    _, _ = await setup(client2, email="other@example.com", name="مشروع آخر")
    other = (await client2.get("/api/v1/businesses")).json()[0]["id"]
    async with app_engine.connect() as c:
        await c.execute(text("SELECT set_config('app.business_id', :b, false)"), {"b": other})
        for t in ("recommendations", "notifications", "monitor_settings"):
            assert (await c.execute(text(f"SELECT count(*) FROM {t}"))).scalar_one() == 0  # noqa: S608
        await c.rollback()


# ------------------------------------------------------------------------------------------ jobs
async def test_scheduled_jobs_run_once_per_key_and_produce_reports(client, migrator_engine):
    base, cats = await setup(client)
    await steady_business(client, base, cats, months=4)
    await txn(client, base, type="sale", txn_date=(TODAY - timedelta(days=40)).isoformat(), amount="30",
              paid="0", payment_method="credit", party_name="أبو سالم")
    r1 = await jobs.run_job("daily_monitor", TODAY)
    assert r1["status"] == "ok" and r1["businesses"] == 1 and r1["errors"] == 0 and r1["created"] >= 1
    assert (await jobs.run_job("daily_monitor", TODAY))["reason"] == "already_ran"

    sunday = TODAY + timedelta(days=(6 - TODAY.weekday()) % 7)
    if sunday > TODAY:
        sunday -= timedelta(days=7)
    assert jobs.due(sunday) [:2] == ["daily_monitor", "weekly_summary"]
    w = await jobs.run_job("weekly_summary", sunday)
    assert w["status"] == "ok" and w["created"] == 1
    first = M0
    assert "monthly_health" in jobs.due(first)
    m = await jobs.run_job("monthly_health", first)
    assert m["status"] == "ok" and m["created"] == 1

    all_items = (await client.get(f"{base}/intel/recommendations?status=all")).json()["items"]
    (ws,) = by_code(all_items, "weekly_summary")
    assert ws["kind"] == "summary" and ws["evidence"]["from"] == (sunday - timedelta(days=7)).isoformat()
    (mh,) = by_code(all_items, "monthly_health")
    assert mh["kind"] == "report" and mh["evidence"]["month"] == month(1)[:7]
    assert mh["evidence"]["score"] is not None and "تقرير صحة المشروع" in mh["text"]["ar"]["title"]
    async with migrator_engine.connect() as c:
        runs = (await c.execute(text("SELECT job_name, status, businesses FROM job_runs ORDER BY job_name"))).all()
    assert [(r[0], r[1], r[2]) for r in runs] == [("daily_monitor", "ok", 1), ("monthly_health", "ok", 1),
                                                   ("weekly_summary", "ok", 1)]


async def test_job_isolates_businesses(client, client2):
    base, cats = await setup(client)
    await steady_business(client, base, cats, months=3)
    base2, cats2 = await setup(client2, email="b2@example.com", name="مشروع ثان")
    await txn(client2, base2, type="sale", txn_date=(TODAY - timedelta(days=40)).isoformat(), amount="30",
              paid="0", payment_method="credit", party_name="زبون ثاني")
    r = await jobs.run_job("daily_monitor", TODAY)
    assert r["businesses"] == 2
    assert not by_code(await recs(client, base), "uncollected_receivables")
    (ar,) = by_code(await recs(client2, base2), "uncollected_receivables")
    assert ar["evidence"]["top"][0]["name"] == "زبون ثاني"


async def test_product_demand_forecast_reports_quantities_not_money(client):
    base, _ = await setup(client)
    p = (await client.post(f"{base}/products", json={"name": "حلوى", "price": "2", "unit_cost": "1"})).json()
    qty = [10, 12, 14, 10, 12, 14]                     # six complete months, sales in every month
    for k, q in zip(range(6, 0, -1), qty, strict=True):
        await txn(client, base, type="sale", txn_date=month(k), payment_method="cash",
                  items=[{"product_id": p["id"], "quantity": str(q)}])
    f = (await client.get(f"{base}/intel/forecast?horizon=3")).json()
    (row,) = f["products"]
    assert row["status"] == "adequate" and row["total_qty"] == "72.000"
    ev = row["evaluation"]
    assert "mae_baisa" not in ev and "naive_mae_baisa" not in ev and "rmse_baisa" not in ev
    # hand check: the backtest picks the method with the lowest MAE among the candidates; MA3 on this saw-tooth
    # series predicts 12 every time from month 4 on -> errors |10-12|, |12-12|, |14-12| over the last 3 points
    assert ev["backtest_points"] == 3
    assert row["method"] == "moving_average_3" and ev["mae_qty"] == "1.333" and row["points"][0]["qty"] == "12"


async def test_job_reports_partial_when_some_businesses_fail(client, client2, monkeypatch):
    base, cats = await setup(client)
    await steady_business(client, base, cats, months=3)
    base2, _ = await setup(client2, email="b3@example.com", name="مشروع يفشل")
    bad = base2.rsplit("/", 1)[1]
    real = jobs.JOBS["daily_monitor"]

    async def flaky(ctx, day):
        if str(ctx.business_id) == bad:
            raise RuntimeError("simulated failure")
        return await real(ctx, day)

    monkeypatch.setitem(jobs.JOBS, "daily_monitor", flaky)
    r = await jobs.run_job("daily_monitor", TODAY)
    assert r["status"] == "partial" and r["businesses"] == 1 and r["errors"] == 1
    # a partial run is not "done": the next tick retries it; dedupe keeps the retry from duplicating anything
    monkeypatch.setitem(jobs.JOBS, "daily_monitor", real)
    before = len(await recs(client, base, "all"))
    r2 = await jobs.run_job("daily_monitor", TODAY)
    assert r2["status"] == "ok" and r2["businesses"] == 2
    assert len(await recs(client, base, "all")) == before


async def test_forecast_and_health_are_rate_limited(client):
    base, _ = await setup(client)
    codes = [(await client.get(f"{base}/intel/health")).status_code for _ in range(31)]
    assert codes[:30] == [200] * 30 and codes[30] == 429


# ------------------------------------------------------------------------------------------ health
async def test_health_indicator_from_ledger(client):
    base, cats = await setup(client)
    await steady_business(client, base, cats, months=6)
    h = (await client.get(f"{base}/intel/health")).json()
    assert h["status"] == "ok" and 0 <= h["score"] <= 100 and h["band"] in ("strong", "fair", "attention")
    comps = {c["code"]: c for c in h["components"]}
    assert set(comps) == {"profitability", "revenue_stability", "expense_control", "cash_flow", "collection",
                          "record_completeness"}
    assert comps["profitability"]["inputs"]["net_margin_pct"] == "66.0"        # (1000 - 340) / 1000
    assert comps["revenue_stability"]["score"] == 100 and comps["collection"]["score"] == 100
    assert len(h["history"]) == 6 and h["history"][-1]["score"] == h["score"]
    assert sum(h["weights"].values()) == 100


# ------------------------------------------------------------------------------------------ assistant insights
async def chat(c, base, message):
    r = await c.post(f"{base}/ai/chat?stream=false", json={"message": message})
    assert r.status_code == 200, r.text
    return r.json()["result"]["message"]


async def test_insight_questions_are_answered_by_tools(client):
    base, cats = await setup(client)
    p = (await client.post(f"{base}/products", json={"name": "حلوى", "price": "2", "unit_cost": "1.800"})).json()
    await steady_business(client, base, cats, months=6)
    await txn(client, base, type="sale", txn_date=month(1), payment_method="cash",
              items=[{"product_id": p["id"], "quantity": "10"}])
    await txn(client, base, type="expense", txn_date=TODAY.isoformat(), amount="25", category_id=cats["packaging"])
    expect = {
        "كيف وضع مشروعي هذا الشهر؟": "status",
        "ليش الأرباح انخفضت؟": "profit_drivers",
        "أي منتج يحقق أعلى ربح؟": "products",
        "كيف أقدر أقلل المصاريف؟": "expense_reduction",
        "هل أحتاج أرفع سعر المنتج؟": "price_review",
        "هل عندي مشكلة في السيولة؟": "liquidity",
    }
    cards = {}
    for q, kind in expect.items():
        m = await chat(client, base, q)
        assert m["cards"] and m["cards"][0]["kind"] == kind, (q, [c["kind"] for c in m["cards"]])
        cards[kind] = (m["cards"][0], m["content"])
    pd, _ = cards["profit_drivers"]
    assert pd["identity_check"] is True                     # drivers add up exactly to the profit change
    er, txt = cards["expense_reduction"]
    assert er["scenario"]["name_en"] == "Rent" and er["scenario"]["monthly_saving_baisa"] == 30_000
    pr, txt = cards["price_review"]
    assert pr["products"][0]["verdict"] == "below_target" and "لن أغير أي سعر" in txt
    assert (await client.get(f"{base}/products/{p['id']}")).json()["price_baisa"] == 2000      # unchanged
    lq, _ = cards["liquidity"]
    assert lq["verdict"] in ("ok", "watch", "risk")


async def test_profit_drivers_do_not_claim_a_drop_when_profit_rose(client):
    base, cats = await setup(client)
    await txn(client, base, type="other_income", txn_date=month(1), amount="100", payment_method="cash")
    await txn(client, base, type="other_income", txn_date=TODAY.replace(day=1).isoformat(), amount="300",
              payment_method="cash")
    m = await chat(client, base, "ليش الأرباح انخفضت هذا الشهر؟")
    assert m["cards"][0]["verdict"] == "up" and "ما انخفضت" in m["content"]


async def test_profit_rise_keeps_its_main_driver_first(client):
    """When profit rose, the largest effect (revenue) must not be cut off behind small negative drivers."""
    base, cats = await setup(client)
    await txn(client, base, type="other_income", txn_date=month(1), amount="100", payment_method="cash")
    await txn(client, base, type="other_income", txn_date=TODAY.replace(day=1).isoformat(), amount="300",
              payment_method="cash")
    for i, key in enumerate(("rent", "packaging", "transport", "marketing", "utilities", "telecom", "supplies")):
        await txn(client, base, type="expense", txn_date=TODAY.replace(day=1).isoformat(), amount=str(i + 1),
                  category_id=cats[key])
    card = (await chat(client, base, "ليش الأرباح انخفضت هذا الشهر؟"))["cards"][0]
    assert card["verdict"] == "up" and card["identity_check"] is True
    assert card["drivers"][0]["code"] == "revenue" and card["drivers"][0]["effect_baisa"] == 200_000
    assert len(card["drivers"]) == 6


async def test_price_below_cost_is_flagged_before_any_transaction(client):
    base, _ = await setup(client)
    p = (await client.post(f"{base}/products", json={"name": "بخور", "price": "1.000", "unit_cost": "1.200"})).json()
    stats = (await client.post(f"{base}/intel/monitor/run")).json()
    assert stats["created"] == 1
    (r,) = await recs(client, base)
    assert r["code"] == "price_below_cost" and r["severity"] == "serious"
    assert r["evidence"]["price_baisa"] == 1000 and r["evidence"]["unit_cost_baisa"] == 1200
    assert r["impact"] == {"amount_baisa": 200, "basis": "loss_per_unit"}
    assert r["action"]["link"] == f"/app/pricing?product={p['id']}"
    check_shape(r)
    assert (await client.get(f"{base}/intel/notifications")).json()["unread"] == 1


# ------------------------------------------------------------------------------------------ safety
async def test_agent_and_monitor_never_act_autonomously(client):
    for t in REGISTRY.values():
        assert t.side_effect in ("none", "proposal")
        assert not re.search(r"transfer|update_price|set_price|share|send|delete|sql", t.name)
    base, cats = await setup(client)
    p = (await client.post(f"{base}/products", json={"name": "كعك", "price": "1", "unit_cost": "1.200"})).json()
    await steady_business(client, base, cats, months=4)
    before = (await client.get(f"{base}/transactions")).json()["total"]
    await client.post(f"{base}/intel/monitor/run")
    await jobs.run_job("daily_monitor", TODAY, force=True)
    m = await chat(client, base, "ارفع سعر الكعك إلى ريالين")
    assert m["cards"][0]["kind"] == "price_review"
    assert (await client.get(f"{base}/transactions")).json()["total"] == before
    assert (await client.get(f"{base}/products/{p['id']}")).json()["price_baisa"] == 1000
    assert all(LINK_RE.match(r["action"]["link"]) for r in await recs(client, base, "all"))
