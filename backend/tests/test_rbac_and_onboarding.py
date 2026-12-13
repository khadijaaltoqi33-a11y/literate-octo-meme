import uuid

from sqlalchemy import text

from app.core.security import hash_password
from tests.conftest import ONBOARDING, STRONG_PW


async def _make_user(migrator_engine, email: str, role: str) -> None:
    async with migrator_engine.begin() as c:
        await c.execute(text("INSERT INTO users (id, email, password_hash, full_name, role) "
                             "VALUES (:i, :e, :h, 'Staff', :r)"),
                        {"i": uuid.uuid4(), "e": email, "h": hash_password(STRONG_PW), "r": role})


async def test_portal_rbac(client, client2, migrator_engine):
    await client.register()
    assert (await client.get("/api/v1/portals/owner/access")).status_code == 200
    for p in ("admin", "financier", "economy"):
        assert (await client.get(f"/api/v1/portals/{p}/access")).status_code == 403
    await _make_user(migrator_engine, "admin@example.com", "admin")
    assert (await client2.login(identifier="admin@example.com")).status_code == 200
    assert (await client2.get("/api/v1/portals/admin/access")).status_code == 200
    assert (await client2.get("/api/v1/portals/owner/access")).status_code == 403
    assert (await client2.get("/api/v1/businesses")).status_code == 403  # admin cannot read owners' businesses


async def test_onboarding_creates_business(client, migrator_engine):
    await client.register()
    r = await client.post("/api/v1/businesses", json=ONBOARDING)
    assert r.status_code == 201, r.text
    b = r.json()
    assert b["name"] == "حلويات الاختبار" and b["my_role"] == "owner" and b["currency"] == "OMR"
    assert b["is_demo"] is False and b["onboarding_completed_at"]
    p = b["profile"]
    assert [e["monthly_baisa"] for e in p["fixed_expenses"]] == [6500, 15000]
    assert p["fixed_expenses_total"] == "21.500" and p["fixed_expenses_total_baisa"] == 21500
    assert p["payment_methods"] == ["cash", "credit"]
    me = (await client.get("/api/v1/auth/me")).json()
    assert me["businesses"][0]["onboarding_completed"] is True
    assert (await client.get(f"/api/v1/businesses/{b['id']}")).json()["name"] == b["name"]
    async with migrator_engine.connect() as c:
        stored = (await c.execute(text("SELECT fixed_expenses FROM business_profiles"))).scalar_one()
        consent = (await c.execute(text("SELECT granted FROM consent_records WHERE consent_type='aggregate_analytics'"))
                   ).scalar_one()
    assert stored == [{"label": "غاز", "monthly_baisa": 6500}, {"label": "إيجار", "monthly_baisa": 15000}]
    assert consent is True


async def test_onboarding_validation(client):
    await client.register()
    cases = [
        {"category": "casino"},
        {"wilayat": "dubai"},
        {"payment_methods": []},
        {"payment_methods": ["bitcoin"]},
        {"has_fixed_expenses": False},  # but list given
        {"fixed_expenses": [{"label": "غاز", "monthly_amount": 6.5}]},       # JSON float rejected
        {"fixed_expenses": [{"label": "غاز", "monthly_amount": "6.5001"}]},  # > 3 decimals
        {"fixed_expenses": [{"label": "غاز", "monthly_amount": "-1"}]},
        {"name": "<b>x</b>"},
        {"name": ""},
    ]
    for patch in cases:
        r = await client.post("/api/v1/businesses", json={**ONBOARDING, **patch})
        assert r.status_code == 422, (patch, r.text)


async def test_onboarding_requires_owner_role_and_csrf(client, migrator_engine):
    await _make_user(migrator_engine, "fin@example.com", "financier")
    await client.login(identifier="fin@example.com")
    assert (await client.post("/api/v1/businesses", json=ONBOARDING)).status_code == 403
    client.auto_csrf = False
    client.headers.pop("x-csrf-token")
    assert (await client.post("/api/v1/businesses", json=ONBOARDING)).status_code == 403
