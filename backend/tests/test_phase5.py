"""Phase 5: financial passport, consent sharing, financier/economy/admin portals, plans and feature flags.

Security-focused: every test exercises the real API against PostgreSQL with RLS on, using the app role."""

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import insert, text

from app.core.security import hash_password
from app.econ.service import protect_1d, protect_2d
from app.econ.synthetic import generate
from app.intel.series import Month
from app.models import EconPanelBusiness, EconPanelMonth
from app.passport.signing import canonical, code_of, sha256_hex, sign, verify
from app.passport.snapshot import compute_sections
from tests.conftest import STRONG_PW
from tests.test_intel_api import M0, month, setup, steady_business, txn

V1 = "/api/v1"


# ============================================================================================== helpers
async def make_org(migrator_engine, kind: str, features: list[str], name="جهة اختبار", active=True) -> uuid.UUID:
    oid = uuid.uuid4()
    async with migrator_engine.begin() as c:
        await c.execute(text("INSERT INTO organizations (id, name_ar, name_en, type) VALUES (:i, :n, :n, :t)"),
                        {"i": oid, "n": name, "t": kind})
        end = datetime.now(UTC) + timedelta(days=365 if active else -1)
        await c.execute(text(
            "INSERT INTO subscriptions (id, organization_id, plan_code, cycle, status, price_baisa, seats, "
            "current_period_end, demo_mode, license_features) VALUES (:i, :o, 'institutional', 'annual', 'active', 0, 5,"
            " :e, true, CAST(:f AS jsonb))"), {"i": uuid.uuid4(), "o": oid, "e": end, "f": str(features).replace("'", '"')})
    return oid


async def make_user(migrator_engine, email: str, role: str, org: uuid.UUID | None = None) -> None:
    async with migrator_engine.begin() as c:
        await c.execute(text("INSERT INTO users (id, email, password_hash, full_name, role, organization_id) "
                             "VALUES (:i, :e, :h, 'Staff', :r, :o)"),
                        {"i": uuid.uuid4(), "e": email, "h": hash_password(STRONG_PW), "r": role, "o": org})


async def login(c, email):
    r = await c.login(identifier=email)
    assert r.status_code == 200, r.text


async def passport_owner(c, email="pp@example.com", name="حلويات الجواز"):
    base, cats = await setup(c, email=email, name=name)
    await steady_business(c, base, cats, months=6)
    return base


async def share(c, base, org, sections=("profile", "revenue", "profit"), days=7):
    p = (await c.post(f"{base}/passport", json={"months": 6})).json()
    body = {"organization_id": str(org), "sections": list(sections), "days": days, "purpose": "test"}
    pv = await c.post(f"{base}/passport/{p['id']}/share/preview", json=body)
    assert pv.status_code == 200, pv.text
    r = await c.post(f"{base}/passport/{p['id']}/shares", json={**body, "accepted": True,
                                                                "preview_digest": pv.json()["preview_digest"]})
    assert r.status_code == 201, r.text
    g = r.json()
    return g, g["link"].rsplit("/", 1)[1], p


@pytest.fixture
async def fin_setup(client, client2, migrator_engine):
    """Owner with 6 complete months + a licensed financier org and its analyst (client2)."""
    org = await make_org(migrator_engine, "financier", ["org_access"], name="صندوق أ")
    await make_user(migrator_engine, "fin@example.com", "financier", org)
    base = await passport_owner(client)
    await login(client2, "fin@example.com")
    return base, org


@pytest.fixture
async def restore_flags(migrator_engine):
    yield
    async with migrator_engine.begin() as c:
        await c.execute(text("UPDATE feature_flags SET enabled = true"))
        await c.execute(text("UPDATE app_settings SET value = '{\"v\": 5}' WHERE key = 'econ_min_group'"))


@pytest.fixture(scope="session")
async def econ_panel(migrator_engine):
    last = (M0 - timedelta(days=1)).replace(day=1)
    biz, rows = generate(last)
    async with migrator_engine.begin() as c:
        await c.execute(text("TRUNCATE econ_panel_businesses, econ_panel_monthly"))
        await c.execute(insert(EconPanelBusiness), biz)
        await c.execute(insert(EconPanelMonth), rows)
    return len(biz)


# ============================================================================================== pure units
def test_compute_sections_matches_hand_calculation():
    ms = [Month(month="2026-01", revenue=1000_000, cogs=400_000, opex=100_000, net_profit=500_000, cash_in=900_000,
                cash_out=450_000, product_sales=1000_000, sales_without_cost=0, transactions=10,
                categories={"rent": 100_000}),
          Month(month="2026-02", revenue=500_000, cogs=200_000, opex=400_000, net_profit=-100_000, cash_in=500_000,
                cash_out=600_000, product_sales=500_000, sales_without_cost=250_000, transactions=0,
                categories={"rent": 100_000, "packaging": 300_000}),
          Month(month="2026-03", revenue=1500_000, cogs=600_000, opex=100_000, net_profit=800_000, cash_in=1600_000,
                cash_out=750_000, product_sales=1500_000, sales_without_cost=0, transactions=12,
                categories={"rent": 100_000})]
    s = compute_sections(ms, category_names={"rent": ("إيجار", "Rent")}, cash_end=1200_000, receivables_end=50_000,
                         payables_end=20_000, health_out=None)
    assert s["revenue"]["total_baisa"] == 3000_000 and s["revenue"]["average_monthly_baisa"] == 1000_000
    assert s["revenue"]["highest_month"] == "2026-03" and s["revenue"]["lowest_month"] == "2026-02"
    assert s["expenses"]["total_baisa"] == 1800_000 and s["expenses"]["average_monthly_baisa"] == 600_000
    # categories: packaging 300 (50.0%), rent 300 (50.0%) -> tie broken by key
    assert [(c["key"], c["share_pct"]) for c in s["expenses"]["top_categories"]] == [("packaging", "50.0"), ("rent", "50.0")]
    assert s["profit"]["total_baisa"] == 1200_000 and s["profit"]["net_margin_pct"] == "40.0"
    assert s["profit"]["profitable_months"] == 2 and s["profit"]["monthly"][1]["margin_pct"] == "-20.0"
    ind = s["indicators"]
    assert ind["gross_margin_pct"] == "60.0"            # (3000 - 1200) / 3000
    assert ind["expense_ratio_pct"] == "60.0"           # 1800 / 3000
    assert ind["revenue_growth_pct"] is None and ind["revenue_growth_basis"] == "need_6_months"
    assert ind["revenue_volatility_cv_pct"] == "40.8"   # pstdev(1000,500,1500)=408.2 / mean 1000
    assert ind["cash_cover_months"] == "2.0"            # 1200 / avg cash out 600
    assert s["cash_flow"]["total_in_baisa"] == 3000_000 and s["cash_flow"]["total_out_baisa"] == 1800_000
    c = s["completeness"]
    assert c["months_with_records"] == 2 and c["transactions"] == 22 and c["sales_with_cost_pct"] == "91.7"
    assert s["health"] is None


def test_signature_detects_any_change():
    snap = {"schema": "x", "sections": {"revenue": {"total_baisa": 1000}}}
    sha, sig = sign(snap)
    assert sha == sha256_hex(canonical(snap)) and verify(snap, sha, sig)
    tampered = {"schema": "x", "sections": {"revenue": {"total_baisa": 1001}}}
    assert not verify(tampered, sha, sig)
    assert not verify(snap, sha, "0" * len(sig))
    assert len(code_of(sha)) == 19 and code_of(sha).count("-") == 3


def test_complementary_suppression_blocks_differencing():
    # total 20 = 8 + 9 + 3 (hidden, <5): showing 8 and 9 would reveal 3 -> the smallest published cell is hidden too
    cells = {"a": {"businesses": 8}, "b": {"businesses": 9}}
    assert protect_1d(20, cells, 5) == {"a"}
    assert protect_1d(22, cells, 5) == set()            # residual 5 >= k: safe
    m = {("w1", "s1"): {"businesses": 6}, ("w1", "s2"): {"businesses": 7}, ("w2", "s1"): {"businesses": 9}}
    hidden = protect_2d(m, {"w1": 15, "w2": 9}, {"s1": 15, "s2": 7}, 5)
    assert ("w1", "s1") in hidden                       # w1 residual 2 -> hide smallest of w1, then s1 consistency


# ============================================================================================== passport & consent
async def test_passport_requires_history_and_is_signed(client):
    base, cats = await setup(client, email="new@example.com")
    r = await client.post(f"{base}/passport", json={"months": 6})
    assert r.status_code == 422 and r.json()["error"]["code"] == "passport_insufficient_data"
    await steady_business(client, base, cats, months=4)
    r = await client.post(f"{base}/passport", json={"months": 12})
    assert r.status_code == 201, r.text
    p = r.json()
    assert p["integrity"] is True and p["months"] == 4
    snap = p["snapshot"]
    assert snap["data_basis"]["code"] == "self_reported_unaudited" and "NOT audited" in snap["data_basis"]["en"]
    assert snap["sections"]["revenue"]["total_baisa"] == 4 * 1000_000
    assert snap["period"]["complete_months_only"] is True
    pdf = await client.get(f"{base}/passport/{p['id']}/pdf?lang=ar")
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")
    assert (await client.post(f"{base}/passport", json={"months": 7})).status_code == 422


async def test_owner_cannot_access_another_business_passport(client, client2):
    base = await passport_owner(client)
    p = (await client.post(f"{base}/passport", json={"months": 6})).json()
    other_base, _ = await setup(client2, email="other@example.com", name="آخر")
    for path in (f"{base}/passport", f"{base}/passport/{p['id']}", f"{base}/shares", f"{base}/info-requests"):
        assert (await client2.get(path)).status_code in (403, 404), path
    # the other owner's own business cannot be used to reach this passport id either
    assert (await client2.get(f"{other_base}/passport/{p['id']}")).status_code == 404


async def test_share_requires_explicit_consent_and_matching_preview(client, fin_setup, migrator_engine):
    base, org = fin_setup
    p = (await client.post(f"{base}/passport", json={"months": 6})).json()
    body = {"organization_id": str(org), "sections": ["revenue"], "days": 7}
    pv = (await client.post(f"{base}/passport/{p['id']}/share/preview", json=body)).json()
    assert "profile" in pv["sections"] and "expenses" in pv["not_shared"]      # profile always included
    assert set(pv["snapshot"]["sections"]) == {"profile", "revenue"}            # exactly what will be shared
    assert pv["organization"]["id"] == str(org) and pv["expires_at"]
    no = await client.post(f"{base}/passport/{p['id']}/shares",
                           json={**body, "accepted": False, "preview_digest": pv["preview_digest"]})
    assert no.status_code == 422, no.text
    changed = {**body, "sections": ["revenue", "expenses"], "accepted": True, "preview_digest": pv["preview_digest"]}
    assert (await client.post(f"{base}/passport/{p['id']}/shares", json=changed)).status_code in (409, 422)
    too_long = (await client.post(f"{base}/passport/{p['id']}/share/preview", json={**body, "days": 365}))
    assert too_long.status_code == 422
    # unlicensed organization cannot receive shares
    bad = await make_org(migrator_engine, "financier", [], name="بلا ترخيص")
    r = await client.post(f"{base}/passport/{p['id']}/share/preview", json={**body, "organization_id": str(bad)})
    assert r.status_code in (403, 404, 422)
    async with migrator_engine.connect() as c:
        n = (await c.execute(text("SELECT count(*) FROM share_grants"))).scalar_one()
    assert n == 0                                                               # nothing was shared


async def test_financier_sees_only_shared_sections_and_access_is_logged(client, client2, fin_setup, migrator_engine):
    base, org = fin_setup
    g, token, _ = await share(client, base, org, sections=("revenue", "profit"))
    assert g["status"] == "active" and g["link_shown_once"] is True
    r = await client2.post(f"{V1}/financier/open", json={"token": token})
    assert r.status_code == 200 and r.json()["grant_id"] == g["id"]
    prof = (await client2.get(f"{V1}/financier/profiles/{g['id']}")).json()
    assert set(prof["snapshot"]["sections"]) == {"profile", "revenue", "profit"}
    assert "expenses" not in prof["snapshot"]["sections"] and "cash_flow" not in prof["snapshot"]["sections"]
    assert prof["integrity"] is True and prof["policy"]["auto_decisions"] is False
    pdf = await client2.get(f"{V1}/financier/profiles/{g['id']}/pdf")
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")
    rq = await client2.post(f"{V1}/financier/profiles/{g['id']}/requests",
                            json={"items": ["bank_statements"], "message": "x"})
    assert rq.status_code == 201
    # owner sees the request and the full access history
    reqs = (await client.get(f"{base}/info-requests")).json()["requests"]
    assert len(reqs) == 1 and reqs[0]["items"] == ["bank_statements"]
    actions = {a["action"] for a in (await client.get(f"{base}/shares")).json()["access"]}
    assert {"link_opened", "viewed", "pdf_downloaded", "info_requested"} <= actions
    # no endpoint lets the financier approve or reject anything
    for path in ("approve", "reject", "decision"):
        assert (await client2.post(f"{V1}/financier/profiles/{g['id']}/{path}", json={})).status_code in (404, 405)
    async with migrator_engine.connect() as c:
        audited = {r[0] for r in await c.execute(text("SELECT DISTINCT action FROM audit_logs WHERE action LIKE 'share.%'"))}
    assert {"share.created", "share.link_opened", "share.viewed", "share.pdf_downloaded", "share.info_requested"} <= audited


async def test_other_financier_org_cannot_see_grant(client, fin_setup, migrator_engine):
    base, org = fin_setup
    g, token, _ = await share(client, base, org)
    org_b = await make_org(migrator_engine, "financier", ["org_access"], name="صندوق ب")
    await make_user(migrator_engine, "finb@example.com", "financier", org_b)
    import httpx

    from app.main import app
    from tests.conftest import Client
    async with Client(transport=httpx.ASGITransport(app=app), base_url="http://testserver") as c3:
        await login(c3, "finb@example.com")
        assert (await c3.get(f"{V1}/financier/profiles/{g['id']}")).status_code == 404
        assert (await c3.post(f"{V1}/financier/open", json={"token": token})).status_code == 404
        assert (await c3.get(f"{V1}/financier/overview")).json()["profiles"] == []
    actions = {a["action"] for a in (await client.get(f"{base}/shares")).json()["access"]}
    assert "denied_wrong_org" in actions


async def test_revoked_and_expired_shares_block_access(client, client2, fin_setup, migrator_engine, app_engine):
    base, org = fin_setup
    g, token, _ = await share(client, base, org)
    assert (await client2.get(f"{V1}/financier/profiles/{g['id']}")).status_code == 200
    r = await client.post(f"{base}/shares/{g['id']}/revoke")
    assert r.status_code == 200 and r.json()["status"] == "revoked"
    for call in (client2.get(f"{V1}/financier/profiles/{g['id']}"), client2.get(f"{V1}/financier/profiles/{g['id']}/pdf"),
                 client2.post(f"{V1}/financier/open", json={"token": token})):
        res = await call
        assert res.status_code == 410 and res.json()["error"]["code"] == "share_revoked"
    consents = (await client.get(f"{base}/shares")).json()["consents"]
    assert [c["granted"] for c in consents if c["subject_id"] == g["id"]] in ([False, True], [True, False])
    # expiry: move the grant's expiry into the past
    g2, token2, _ = await share(client, base, org)
    async with migrator_engine.begin() as c:
        await c.execute(text("UPDATE share_grants SET created_at = now() - interval '2 days', "
                             "expires_at = now() - interval '1 minute' WHERE id = :i"), {"i": g2["id"]})
    res = await client2.get(f"{V1}/financier/profiles/{g2['id']}")
    assert res.status_code == 410 and res.json()["error"]["code"] == "share_expired"
    assert (await client2.post(f"{V1}/financier/open", json={"token": token2})).status_code == 410
    statuses = {s["id"]: s["status"] for s in (await client.get(f"{base}/shares")).json()["shares"]}
    assert statuses == {g["id"]: "revoked", g2["id"]: "expired"}
    # the RLS policy itself hides revoked/expired grants from the organization (direct app-role query)
    async with migrator_engine.connect() as c:
        uid = (await c.execute(text("SELECT id FROM users WHERE email = 'fin@example.com'"))).scalar_one()
    async with app_engine.begin() as c:
        await c.execute(text("SELECT set_config('app.user_id', :u, true)"), {"u": str(uid)})
        assert (await c.execute(text("SELECT count(*) FROM share_grants"))).scalar_one() == 0
    actions = [a["action"] for a in (await client.get(f"{base}/shares")).json()["access"]]
    assert "denied_revoked" in actions and "denied_expired" in actions


async def test_verify_endpoints_return_metadata_only(client, fin_setup, client2):
    base, org = fin_setup
    g, _, _ = await share(client, base, org)
    v = (await client2.get(f"{V1}/verify?code={g['code']}")).json()
    assert v["found"] and v["valid_signature"] and v["share_status"] == "active"
    assert "revenue_baisa" not in str(v) and "total_baisa" not in str(v)
    pdf = (await client2.get(f"{V1}/financier/profiles/{g['id']}/pdf")).content
    ok = (await client2.post(f"{V1}/verify/pdf", files={"file": ("a.pdf", pdf, "application/pdf")})).json()
    assert ok["pdf_matches"] is True
    bad = (await client2.post(f"{V1}/verify/pdf", files={"file": ("a.pdf", pdf + b" ", "application/pdf")})).json()
    assert bad["pdf_matches"] is False and bad["found"] is False
    assert (await client2.get(f"{V1}/verify?code=0000-0000-0000-0000")).json() == {"found": False}


# ============================================================================================== plans & flags
async def test_plan_gating_and_demo_checkout(client):
    base, cats = await setup(client, email="plan@example.com")
    await steady_business(client, base, cats, months=4)
    s = (await client.get(f"{base}/subscription")).json()
    assert s["plan"] == "professional" and s["state"] == "trial"                # new businesses get a trial
    no = await client.post(f"{base}/subscription", json={"plan_code": "free", "cycle": "monthly", "confirm_demo": False})
    assert no.status_code == 422, no.text
    r = await client.post(f"{base}/subscription", json={"plan_code": "free", "cycle": "monthly", "confirm_demo": True})
    assert r.status_code == 200 and r.json()["plan"] == "free"
    for method, path, body in (("POST", f"{base}/passport", {"months": 6}), ("GET", f"{base}/intel/forecast", None),
                               ("GET", f"{base}/intel/health", None), ("GET", f"{base}/reports/pdf", None),
                               ("POST", f"{base}/pricing/calculate",
                                {"raw_materials": "1", "quantity": "1", "margin_pct": "10"})):
        res = await client.request(method, path, json=body)
        assert res.status_code == 402 and res.json()["error"]["code"] == "plan_required", path
    # free features keep working: records and the basic dashboard
    await txn(client, base, type="other_income", txn_date=month(0, 1), amount="5", payment_method="cash")
    assert (await client.get(f"{base}/dashboard?period=month")).status_code == 200
    up = await client.post(f"{base}/subscription",
                           json={"plan_code": "professional", "cycle": "annual", "confirm_demo": True})
    assert up.json()["subscription"]["price_baisa"] == 49_000 and up.json()["subscription"]["demo_mode"] is True
    assert (await client.get(f"{base}/intel/health")).status_code == 200


async def test_expired_trial_falls_back_to_free(client, migrator_engine):
    base, _ = await setup(client, email="trial@example.com")
    async with migrator_engine.begin() as c:
        await c.execute(text("UPDATE subscriptions SET trial_ends_at = now() - interval '1 day', "
                             "current_period_end = now() - interval '1 day' WHERE business_id IS NOT NULL"))
    s = (await client.get(f"{base}/subscription")).json()
    assert s["plan"] == "free" and s["state"] == "trial_ended"
    assert (await client.get(f"{base}/intel/forecast")).status_code == 402


async def test_feature_flags_disable_features(client, client2, fin_setup, migrator_engine, restore_flags):
    base, org = fin_setup
    g, _, p = await share(client, base, org)
    async with migrator_engine.begin() as c:
        await c.execute(text("UPDATE feature_flags SET enabled = false "
                             "WHERE key IN ('passport_sharing', 'financier_portal')"))
    r = await client.post(f"{base}/passport/{p['id']}/share/preview",
                          json={"organization_id": str(org), "sections": ["revenue"]})
    assert r.status_code == 503 and r.json()["error"]["code"] == "feature_disabled"
    assert (await client2.get(f"{V1}/financier/profiles/{g['id']}")).status_code == 503
    assert (await client.post(f"{base}/shares/{g['id']}/revoke")).status_code == 200   # revocation always possible


# ============================================================================================== economy
@pytest.fixture
async def econ_client(client2, migrator_engine, econ_panel):
    org = await make_org(migrator_engine, "economic_dev", ["econ_analytics"], name="مرصد")
    await make_user(migrator_engine, "econ@example.com", "econ_analyst", org)
    await login(client2, "econ@example.com")
    return client2


async def test_economy_publishes_only_groups_of_at_least_k(econ_client, econ_panel):
    o = (await econ_client.get(f"{V1}/economy/overview?source=synthetic&months=12")).json()
    assert o["meta"]["synthetic"] is True and "Synthetic" in o["meta"]["label"]["en"] and o["meta"]["k"] == 5
    assert o["total"]["businesses"] == econ_panel
    shown = [c for c in o["wilayats"] + o["sectors"] + o["matrix"] if not c["suppressed"]]
    assert shown and all(c["businesses"] >= 5 for c in shown)
    assert o["suppression"]["matrix_cells_hidden_or_empty"] > 0               # the panel has small cells
    assert o["suppression"]["complementary"] > 0
    for c in o["matrix"]:
        if c["suppressed"]:
            assert set(c) <= {"suppressed", "wilayat", "sector", "reason"}       # no figures leak
    # rounding: totals to 100 OMR
    assert all(c["revenue_baisa"] % 100_000 == 0 for c in shown)
    # differencing across a filter cannot reveal a hidden cell: published parts of a wilayat never sum to n-1..n-4
    for w in o["wilayats"]:
        if w["suppressed"]:
            continue
        f = (await econ_client.get(f"{V1}/economy/overview?months=12&wilayat={w['wilayat']}")).json()
        parts = sum(s["businesses"] for s in f["sectors"] if not s["suppressed"])
        assert parts == w["businesses"] or w["businesses"] - parts >= 5


async def test_economy_k_cannot_go_below_5(econ_client, client, migrator_engine, app_engine, restore_flags):
    async with migrator_engine.begin() as c:
        uid = (await c.execute(text("SELECT id FROM users WHERE email = 'econ@example.com'"))).scalar_one()
    async with app_engine.begin() as c:
        await c.execute(text("SELECT set_config('app.user_id', :u, true)"), {"u": str(uid)})
        rows = (await c.execute(text("SELECT businesses FROM econ_aggregate('synthetic', 'wilayat_sector', "
                                     "'2000-01-01', '2100-01-01', 1)"))).scalars().all()
    assert rows and min(rows) >= 5
    # admins cannot configure a smaller group size
    await make_user(migrator_engine, "adm@example.com", "admin")
    await login(client, "adm@example.com")
    r = await client.patch(f"{V1}/admin/settings/econ_min_group", json={"value": 3})
    assert r.status_code == 422


async def test_economy_access_control(client, client2, fin_setup, migrator_engine, econ_panel, app_engine):
    # owner and financier: 403
    assert (await client.get(f"{V1}/economy/overview")).status_code == 403
    assert (await client2.get(f"{V1}/economy/overview")).status_code == 403
    # an econ analyst without a licence: 403
    org = await make_org(migrator_engine, "economic_dev", ["econ_analytics"], active=False)
    await make_user(migrator_engine, "nolic@example.com", "econ_analyst", org)
    await client.post(f"{V1}/auth/logout")
    await login(client, "nolic@example.com")
    assert (await client.get(f"{V1}/economy/overview")).status_code == 403
    # the aggregate function refuses non-econ roles even when called directly
    async with migrator_engine.connect() as c:
        uid = (await c.execute(text("SELECT id FROM users WHERE email = 'fin@example.com'"))).scalar_one()
    async with app_engine.connect() as c:
        await c.execute(text("SELECT set_config('app.user_id', :u, false)"), {"u": str(uid)})
        with pytest.raises(Exception, match="not allowed"):
            await c.execute(text("SELECT * FROM econ_aggregate('synthetic', 'wilayat', '2000-01-01', '2100-01-01', 5)"))
    # raw panel rows are not readable by the API role
    async with app_engine.connect() as c:
        with pytest.raises(Exception, match="permission denied"):
            await c.execute(text("SELECT * FROM econ_panel_businesses LIMIT 1"))


async def test_economy_csv_needs_institutional_reports_licence(econ_client, migrator_engine):
    assert (await econ_client.get(f"{V1}/economy/export.csv")).status_code == 403
    async with migrator_engine.begin() as c:
        await c.execute(text("UPDATE subscriptions SET license_features = '[\"econ_analytics\", \"institutional_reports\"]' "
                             "WHERE organization_id IS NOT NULL"))
    r = await econ_client.get(f"{V1}/economy/export.csv")
    assert r.status_code == 200 and r.text.startswith("﻿") and "synthetic" in r.text.lower()
    async with migrator_engine.connect() as c:
        n = (await c.execute(text("SELECT count(*) FROM audit_logs WHERE action = 'economy.exported'"))).scalar_one()
    assert n == 1


# ============================================================================================== admin
async def test_admin_and_support_permissions_are_enforced_and_audited(client, client2, migrator_engine, restore_flags):
    await make_user(migrator_engine, "adm@example.com", "admin")
    await make_user(migrator_engine, "sup@example.com", "support")
    owner_c = client
    base, _ = await setup(owner_c, email="o@example.com")
    await login(client2, "sup@example.com")
    for area in ("overview", "users", "businesses", "organizations", "subscriptions", "ai", "audit", "security",
                 "feedback", "flags", "settings", "permissions", "health"):
        assert (await client2.get(f"{V1}/admin/{area}")).status_code == 200, area
    users = (await client2.get(f"{V1}/admin/users")).json()["items"]
    assert all("***" in u["email"] for u in users if u["email"])                # support sees masked emails
    assert (await client2.patch(f"{V1}/admin/flags/ai_voice", json={"enabled": False})).status_code == 403
    assert (await client2.patch(f"{V1}/admin/settings/trial_days", json={"value": 10})).status_code == 403
    # admin: may manage, but sees no ledger data
    await client2.post(f"{V1}/auth/logout")
    await login(client2, "adm@example.com")
    assert (await client2.patch(f"{V1}/admin/flags/ai_voice", json={"enabled": False})).status_code == 200
    assert (await client2.get(f"{base}/transactions")).status_code == 403
    biz = (await client2.get(f"{V1}/admin/businesses")).json()
    assert biz["note"] == "metadata_and_counts_only" and "revenue" not in str(biz)
    me = (await client2.get(f"{V1}/admin/users")).json()["items"]
    my_id = next(u["id"] for u in me if u["email"] == "adm@example.com")
    assert (await client2.patch(f"{V1}/admin/users/{my_id}", json={"status": "suspended"})).status_code in (409, 422)
    # owners and financiers can't reach the admin API at all
    assert (await owner_c.get(f"{V1}/admin/overview")).status_code == 403
    async with migrator_engine.connect() as c:
        acts = {r[0] for r in await c.execute(text("SELECT action FROM audit_logs"))}
    assert {"admin.viewed", "admin.flag_changed", "security.admin_forbidden", "security.forbidden_role"} <= acts


async def test_admin_can_suspend_business(client, client2, migrator_engine):
    await make_user(migrator_engine, "adm@example.com", "admin")
    base, _ = await setup(client, email="s@example.com")
    bid = base.rsplit("/", 1)[1]
    await login(client2, "adm@example.com")
    r = await client2.patch(f"{V1}/admin/businesses/{bid}", json={"status": "suspended", "reason": "t"})
    assert r.status_code == 200
    r = await client.get(f"{base}/dashboard?period=month")
    assert r.status_code == 403 and r.json()["error"]["code"] == "business_suspended"
