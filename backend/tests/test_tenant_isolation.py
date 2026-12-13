import uuid

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from tests.conftest import ONBOARDING


async def _two_owners(client, client2):
    await client.register(email="a@example.com")
    a = (await client.post("/api/v1/businesses", json=ONBOARDING)).json()
    await client2.register(email="b@example.com")
    b = (await client2.post("/api/v1/businesses", json={**ONBOARDING, "name": "مشروع ب"})).json()
    return a, b


async def test_api_cannot_read_other_tenant(client, client2):
    a, b = await _two_owners(client, client2)
    r = await client2.get(f"/api/v1/businesses/{a['id']}")
    assert r.status_code == 404  # not 403: existence is not revealed
    assert [x["id"] for x in (await client2.get("/api/v1/businesses")).json()] == [b["id"]]
    assert (await client.get(f"/api/v1/businesses/{uuid.uuid4()}")).status_code == 404


async def _as_app(app_engine, user_id="", business_id=""):
    conn = await app_engine.connect()
    await conn.execute(text("SELECT set_config('app.user_id', :u, false), set_config('app.business_id', :b, false)"),
                       {"u": str(user_id), "b": str(business_id)})
    return conn


async def test_rls_blocks_reads_without_or_with_wrong_context(client, client2, app_engine, migrator_engine):
    a, b = await _two_owners(client, client2)
    async with migrator_engine.connect() as c:
        b_user = (await c.execute(text("SELECT id FROM users WHERE email='b@example.com'"))).scalar_one()
    conn = await _as_app(app_engine)
    try:
        for t in ("businesses", "business_profiles", "business_members", "consent_records"):
            assert (await conn.execute(text(f"SELECT count(*) FROM {t}"))).scalar_one() == 0, t  # noqa: S608
    finally:
        await conn.close()
    conn = await _as_app(app_engine, user_id=b_user)
    try:
        ids = (await conn.execute(text("SELECT id::text FROM businesses"))).scalars().all()
        assert ids == [b["id"]]
        assert (await conn.execute(text("SELECT count(*) FROM business_profiles"))).scalar_one() == 0
    finally:
        await conn.close()
    conn = await _as_app(app_engine, user_id=b_user, business_id=b["id"])
    try:
        rows = (await conn.execute(text("SELECT business_id::text FROM business_profiles"))).scalars().all()
        assert rows == [b["id"]]
    finally:
        await conn.close()


async def test_rls_blocks_cross_tenant_writes(client, client2, app_engine):
    a, b = await _two_owners(client, client2)
    conn = await _as_app(app_engine, business_id=b["id"])
    try:
        upd = await conn.execute(text("UPDATE businesses SET name='hacked' WHERE id = :a"), {"a": a["id"]})
        assert upd.rowcount == 0
        with pytest.raises(DBAPIError):
            await conn.execute(text("INSERT INTO business_members (business_id, user_id, member_role, created_at) "
                                    "SELECT :a, user_id, 'member', now() FROM business_members LIMIT 1"),
                               {"a": a["id"]})
    finally:
        await conn.rollback()
        await conn.close()


async def test_app_role_cannot_tamper_with_audit_log_or_bypass(client, app_engine):
    await client.register()
    conn = await app_engine.connect()
    try:
        for stmt in ("UPDATE audit_logs SET action='x'", "DELETE FROM audit_logs",
                     "DELETE FROM businesses", "SET row_security = off; SELECT 1 FROM businesses",
                     "CREATE TABLE evil (id int)", "TRUNCATE users"):
            with pytest.raises(DBAPIError):
                await conn.execute(text(stmt))
            await conn.rollback()
        is_bypass = (await conn.execute(text("SELECT rolbypassrls OR rolsuper FROM pg_roles WHERE rolname=current_user"))
                     ).scalar_one()
        assert is_bypass is False
    finally:
        await conn.close()


async def test_demo_and_real_records_are_separated(client):
    r = await client.register(email="real@example.com")
    assert r.json()["is_demo"] is False
    b = (await client.post("/api/v1/businesses", json=ONBOARDING)).json()
    assert b["is_demo"] is False
