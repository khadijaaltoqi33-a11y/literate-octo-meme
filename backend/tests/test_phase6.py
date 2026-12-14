"""Phase 6: guided demonstration mode — one-click demo sign-in and confirmed demo reset.

Security focus: demo mode is off by default and refused in production; one-click sign-in only reaches fictional
demo accounts (never staff/admin, never a real account); a reset needs an explicit confirmation and only touches
a demonstration business of its owner."""

import uuid
from datetime import date

import pytest
from pydantic import ValidationError
from sqlalchemy import text

from app.core.config import Settings, get_settings
from app.core.security import hash_password
from tests.conftest import STRONG_PW
from tests.test_intel_api import setup, txn

V1 = "/api/v1"


@pytest.fixture
def demo_on():
    s = get_settings()
    s.demo_mode = True
    yield s
    s.demo_mode = False


async def demo_user(migrator_engine, local: str, role: str = "owner", is_demo: bool = True) -> uuid.UUID:
    uid = uuid.uuid4()
    async with migrator_engine.begin() as c:
        await c.execute(text("INSERT INTO users (id, email, password_hash, full_name, role, is_demo) "
                             "VALUES (:i, :e, :h, 'حساب تجريبي', :r, :d)"),
                        {"i": uid, "e": f"{local}@demo.dafter.example", "h": hash_password(STRONG_PW), "r": role,
                         "d": is_demo})
    return uid


async def make_demo_business(client, migrator_engine, email="salem@example.com"):
    base, cats = await setup(client, email=email)
    bid = base.rsplit("/", 1)[1]
    async with migrator_engine.begin() as c:
        await c.execute(text("UPDATE businesses SET is_demo = true WHERE id = :b"), {"b": bid})
        await c.execute(text("UPDATE users SET is_demo = true WHERE email = :e"), {"e": email})
    return base, cats, bid


def test_demo_mode_is_refused_in_production():
    s = get_settings()
    base = {"dafter_app_password": s.dafter_app_password, "dafter_migrator_password": s.dafter_migrator_password,
            "jwt_secret": s.jwt_secret, "cookie_secure": True, "cors_origins": "https://dafter.example"}
    with pytest.raises(ValidationError):
        Settings(app_env="production", demo_mode=True, **base)  # type: ignore[arg-type]
    assert Settings(app_env="production", demo_mode=False, **base).demo_mode is False  # type: ignore[arg-type]


async def test_demo_mode_off_by_default(client, migrator_engine):
    assert get_settings().demo_mode is False
    await demo_user(migrator_engine, "umsalem")
    assert (await client.get(f"{V1}/demo/status")).json() == {"enabled": False}
    await client.csrf()
    r = await client.post(f"{V1}/demo/start", json={"account": "umsalem"})
    assert r.status_code == 404 and r.json()["error"]["code"] == "demo_disabled"


async def test_one_click_sign_in_only_reaches_fictional_accounts(client, migrator_engine, demo_on):
    st = (await client.get(f"{V1}/demo/status")).json()
    assert st["enabled"] is True
    assert [p["account"] for p in st["profiles"]] == ["umsalem", "aisha", "maryam"]
    assert "password" not in str(st).lower()
    await client.csrf()

    # staff accounts are not offered at all (schema-level refusal)
    for acct in ("admin", "support", "khalid", "salem"):
        r = await client.post(f"{V1}/demo/start", json={"account": acct})
        assert r.status_code == 422, acct

    # missing account, or an account on the demo domain that is not flagged demo / has the wrong role
    assert (await client.post(f"{V1}/demo/start", json={"account": "umsalem"})).status_code == 404
    await demo_user(migrator_engine, "aisha", is_demo=False)
    assert (await client.post(f"{V1}/demo/start", json={"account": "aisha"})).status_code == 404
    await demo_user(migrator_engine, "analyst", role="admin")
    assert (await client.post(f"{V1}/demo/start", json={"account": "analyst"})).status_code == 404

    uid = await demo_user(migrator_engine, "umsalem")
    r = await client.post(f"{V1}/demo/start", json={"account": "umsalem"})
    assert r.status_code == 200, r.text
    assert r.json()["is_demo"] is True and r.json()["role"] == "owner"
    me = (await client.get(f"{V1}/auth/me")).json()
    assert me["id"] == str(uid)
    async with migrator_engine.connect() as c:
        n = (await c.execute(text("SELECT count(*) FROM audit_logs WHERE action = 'auth.demo_login' "
                                  "AND actor_user_id = :u"), {"u": uid})).scalar_one()
    assert n == 1


async def test_demo_reset_requires_confirmation_and_restores_seeded_state(client, migrator_engine, demo_on):
    base, cats, bid = await make_demo_business(client, migrator_engine)
    # nothing yet: the first populate happens through reset (same code path as the seed script)
    r = await client.post(f"{base}/demo/reset", json={"confirm": "yes"})
    assert r.status_code == 422 and r.json()["error"]["code"] == "confirmation_required"
    assert (await client.post(f"{base}/demo/reset", json={})).status_code == 422
    async with migrator_engine.connect() as c:
        assert (await c.execute(text("SELECT count(*) FROM transactions WHERE business_id = :b"),
                                {"b": bid})).scalar_one() == 0

    r = await client.post(f"{base}/demo/reset", json={"confirm": "RESET"})
    assert r.status_code == 200, r.text
    first = r.json()
    assert first["transactions"] > 300 and first["recommendations"] >= 3

    # something a judge did during the demo... (the ledger setup, categories included, was recreated)
    cats = {x["key"]: x["id"] for x in (await client.get(f"{base}/categories?kind=expense")).json()}
    t = await txn(client, base, type="expense", amount="77.777", category_id=cats["packaging"], payment_method="cash",
                  txn_date=date.today().isoformat())
    async with migrator_engine.connect() as c:
        assert (await c.execute(text("SELECT count(*) FROM transactions WHERE id = :t"),
                                {"t": t["id"]})).scalar_one() == 1
    # ...is gone after a reset, and the deterministic seeded state comes back identical
    r = await client.post(f"{base}/demo/reset", json={"confirm": "RESET"})
    assert r.status_code == 200 and r.json()["transactions"] == first["transactions"]
    async with migrator_engine.connect() as c:
        assert (await c.execute(text("SELECT count(*) FROM transactions WHERE id = :t"),
                                {"t": t["id"]})).scalar_one() == 0
        assert (await c.execute(text("SELECT count(*) FROM transactions WHERE business_id = :b AND source <> 'demo'"),
                                {"b": bid})).scalar_one() == 0
        codes = set((await c.execute(text("SELECT code FROM recommendations WHERE business_id = :b"),
                                      {"b": bid})).scalars())
        plan = (await c.execute(text("SELECT plan_code || ':' || status FROM subscriptions WHERE business_id = :b"),
                                {"b": bid})).scalar_one()
        audits = (await c.execute(text("SELECT count(*) FROM audit_logs WHERE business_id = :b AND action = 'demo.reset'"),
                                  {"b": bid})).scalar_one()
    assert {"expense_category_rise", "uncollected_receivables", "high_margin_product"} <= codes
    assert plan == "professional:active"
    assert audits == 2
    dash = (await client.get(f"{base}/dashboard?period=year")).json()
    assert dash["has_data"] is True and dash["position"]["receivables"] > 0


async def test_demo_reset_is_limited_to_demo_businesses_of_the_owner(client, client2, migrator_engine, demo_on):
    base, _ = await setup(client)                          # a real (non-demo) business
    r = await client.post(f"{base}/demo/reset", json={"confirm": "RESET"})
    assert r.status_code == 403 and r.json()["error"]["code"] == "not_demo_business"

    demo_base, _, bid = await make_demo_business(client2, migrator_engine, email="demo2@example.com")
    # another user cannot reach it (tenant isolation answers 404)
    assert (await client.post(f"{demo_base}/demo/reset", json={"confirm": "RESET"})).status_code == 404
    # and with demo mode off the endpoint does not exist for anyone
    demo_on.demo_mode = False
    r = await client2.post(f"{demo_base}/demo/reset", json={"confirm": "RESET"})
    assert r.status_code == 404 and r.json()["error"]["code"] == "demo_disabled"
    async with migrator_engine.connect() as c:
        assert (await c.execute(text("SELECT count(*) FROM transactions WHERE business_id = :b"),
                                {"b": bid})).scalar_one() == 0
