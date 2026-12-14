"""Phase 7 — security audit regression tests (findings fixed in this phase + account rights)."""

import io
import uuid
import zipfile
from datetime import UTC, date, datetime, timedelta

import pytest
from pydantic import ValidationError
from sqlalchemy import text

from app.core.config import Settings, get_settings
from tests.conftest import ONBOARDING, STRONG_PW

V1 = "/api/v1"
NEW_PW = "Wadi-Bani-Khalid-2027"


async def owner(c, email):
    await c.register(email=email)
    b = (await c.post(f"{V1}/businesses", json={**ONBOARDING, "name": "مشروع الأمان"})).json()
    return f"{V1}/businesses/{b['id']}", b["id"]


async def sale(c, base, desc="بيع", amount="5"):
    r = await c.post(f"{base}/transactions", json={"type": "sale", "txn_date": date.today().isoformat(),
                                                   "amount": amount, "payment_method": "cash", "description": desc,
                                                   "idempotency_key": uuid.uuid4().hex, "allow_duplicate": True})
    return r


# ----------------------------------------------------------------------------------------- configuration
def test_production_requires_secure_cookies_and_https_origins():
    s = get_settings()
    base = {"dafter_app_password": s.dafter_app_password, "dafter_migrator_password": s.dafter_migrator_password,
            "jwt_secret": s.jwt_secret}
    with pytest.raises(ValidationError):
        Settings(app_env="production", cookie_secure=False, cors_origins="https://a.example", **base)
    with pytest.raises(ValidationError):
        Settings(app_env="production", cookie_secure=True, cors_origins="*", **base)
    with pytest.raises(ValidationError):
        Settings(app_env="production", cookie_secure=True, cors_origins="http://a.example", **base)
    ok = Settings(app_env="production", cookie_secure=True, cors_origins="https://a.example", **base)
    assert ok.cookie_secure and not ok.demo_mode


# ---------------------------------------------------------------------------------------------- inputs
async def test_oversized_bodies_are_refused_before_parsing(client):
    await client.csrf()
    big = b"x" * (13 * 1024 * 1024)
    r = await client.post(f"{V1}/auth/login", content=big, headers={"content-type": "application/json"})
    assert r.status_code == 413 and r.json()["error"]["code"] == "payload_too_large"


async def test_search_wildcards_match_literally(client):
    base, _ = await owner(client, "wild@example.com")
    assert (await sale(client, base, "بيع عادي")).status_code == 201
    assert (await sale(client, base, "خصم 50% للعميل")).status_code == 201
    pct = (await client.get(f"{base}/transactions", params={"q": "%"})).json()
    assert pct["total"] == 1 and "50%" in pct["items"][0]["description"]
    under = (await client.get(f"{base}/transactions", params={"q": "_"})).json()
    assert under["total"] == 0
    assert (await client.get(f"{base}/products", params={"q": "%"})).json() == []


async def test_markup_is_never_stored_as_html(client):
    base, _ = await owner(client, "xss@example.com")
    r = await sale(client, base, "<script>alert(1)</script>")
    # either refused by validation or stored as inert text (React escapes text; no HTML rendering anywhere)
    if r.status_code == 201:
        assert r.json()["transaction"]["description"] in ("<script>alert(1)</script>", "scriptalert(1)/script")
    else:
        assert r.status_code == 422


@pytest.mark.parametrize("amount", ["1e3", "1E-2", "NaN", "Infinity", "1,0,0", "0x10", "١e٣"])
async def test_amounts_in_scientific_or_odd_notation_are_refused(client, amount):
    base, _ = await owner(client, f"sci{uuid.uuid4().hex[:6]}@example.com")
    assert (await sale(client, base, amount=amount)).status_code == 422


# ----------------------------------------------------------------------------------------- AI gateway
async def test_tool_gateway_refuses_unknown_tools_extra_args_and_wrong_roles(client, app_engine):
    """Whatever a language model emits, only registered tools with schema-valid arguments, allowed for the
    member's role, can run — and nothing outside the tool registry (SQL, shell, HTTP) is reachable."""
    from sqlalchemy.ext.asyncio import async_sessionmaker

    from app.ai.tools import REGISTRY, ToolDenied, run_tool
    from app.finance.deps import open_business
    from app.models import User

    base, bid = await owner(client, "tools@example.com")
    assert (await sale(client, base)).status_code == 201
    async with async_sessionmaker(app_engine, expire_on_commit=False)() as db:
        from sqlalchemy import select

        from app.core.db import apply_tenant_now, set_tenant
        uid = (await client.get(f"{V1}/auth/me")).json()["id"]
        set_tenant(db, user_id=uuid.UUID(uid))
        await apply_tenant_now(db)
        user = (await db.execute(select(User).where(User.id == uuid.UUID(uid)))).scalar_one()
        ctx = await open_business(db, user, uuid.UUID(bid))
        for name, args in [("execute_sql", {"sql": "DROP TABLE transactions"}), ("shell", {"cmd": "rm -rf /"}),
                           ("http_get", {"url": "http://169.254.169.254/"})]:
            with pytest.raises(ToolDenied, match="unknown_tool"):
                await run_tool(ctx, name, args)
        with pytest.raises(ToolDenied, match="invalid_arguments"):
            await run_tool(ctx, "business_status", {"period": "month", "sql": "1; DROP TABLE x"})
        with pytest.raises(ToolDenied, match="invalid_arguments"):
            await run_tool(ctx, "business_status", {"period": "'; DELETE FROM transactions; --"})
        writer = [n for n, t in REGISTRY.items() if "member" not in t.roles]
        if writer:
            ctx.member_role = "member"
            with pytest.raises(ToolDenied, match="role_not_allowed"):
                await run_tool(ctx, writer[0], {})
        await db.commit()
    assert (await client.get(f"{base}/transactions")).json()["total"] == 1   # nothing changed
    assert {t for t in REGISTRY} and not any(k in REGISTRY for k in ("execute_sql", "shell", "http_get"))


# ------------------------------------------------------------------------------------- account rights
async def test_password_change_signs_out_other_sessions(client, client2):
    await owner(client, "pw@example.com")
    assert (await client2.login(identifier="pw@example.com")).status_code == 200
    r = await client.post(f"{V1}/auth/password", json={"current_password": "wrong-password-1", "new_password": NEW_PW})
    assert r.status_code == 403
    r = await client.post(f"{V1}/auth/password", json={"current_password": STRONG_PW, "new_password": "short"})
    assert r.status_code == 422
    r = await client.post(f"{V1}/auth/password", json={"current_password": STRONG_PW, "new_password": STRONG_PW})
    assert r.status_code == 422
    r = await client.post(f"{V1}/auth/password", json={"current_password": STRONG_PW, "new_password": NEW_PW})
    assert r.status_code == 204
    assert (await client.get(f"{V1}/auth/me")).status_code == 200          # this device keeps a fresh session
    await client2.csrf()
    assert (await client2.post(f"{V1}/auth/refresh")).status_code == 401    # the other device is signed out
    assert (await client2.login(identifier="pw@example.com")).status_code == 401
    assert (await client2.login(identifier="pw@example.com", password=NEW_PW)).status_code == 200


async def test_export_contains_only_own_data(client, client2):
    base, bid = await owner(client, "exp@example.com")
    await sale(client, base, "بيع للتصدير", "7.250")
    _, other = await owner(client2, "other@example.com")
    r = await client.get(f"{V1}/auth/me/export")
    assert r.status_code == 200 and r.headers["content-type"] == "application/zip"
    z = zipfile.ZipFile(io.BytesIO(r.content))
    names = z.namelist()
    assert "account.json" in names and f"business-{bid}/transactions.csv" in names
    assert not any(other in n for n in names)
    assert "بيع للتصدير" in z.read(f"business-{bid}/transactions.csv").decode("utf-8-sig")
    assert "password" not in z.read("account.json").decode()


async def test_account_deletion_grace_period_cancel_and_purge(client, client2, migrator_engine):
    from app.auth.account import purge_due_accounts

    base, bid = await owner(client, "del@example.com")
    await sale(client, base, "سجل سيُحذف")
    base2, bid2 = await owner(client2, "keep@example.com")
    await sale(client2, base2, "سجل يبقى")

    r = await client.post(f"{V1}/auth/me/delete", json={"password": STRONG_PW, "confirm": "yes"})
    assert r.status_code == 422
    r = await client.post(f"{V1}/auth/me/delete", json={"password": "not-my-password", "confirm": "DELETE"})
    assert r.status_code == 403
    r = await client.post(f"{V1}/auth/me/delete", json={"password": STRONG_PW, "confirm": "DELETE"})
    assert r.status_code == 200 and r.json()["status"] == "pending_deletion"
    assert (await client.get(f"{V1}/auth/me")).status_code == 401              # signed out at once
    # signing in during the grace period cancels the request
    assert (await client.login(identifier="del@example.com")).status_code == 200
    assert (await client.get(f"{base}/transactions")).json()["total"] == 1
    # request again (the limiter allows 3 deletion requests a minute), then purge as if 8 days had passed
    from app.core.ratelimit import limiter
    limiter.reset()
    r = await client.post(f"{V1}/auth/me/delete", json={"password": STRONG_PW, "confirm": "DELETE"})
    assert r.status_code == 200
    assert await purge_due_accounts(datetime.now(UTC)) == []                     # still inside the grace period
    purged = await purge_due_accounts(datetime.now(UTC) + timedelta(days=8))
    assert len(purged) == 1
    async with migrator_engine.connect() as c:
        assert (await c.execute(text("SELECT count(*) FROM users WHERE email = 'del@example.com'"))).scalar_one() == 0
        assert (await c.execute(text("SELECT count(*) FROM businesses WHERE id = :b"), {"b": bid})).scalar_one() == 0
        assert (await c.execute(text("SELECT count(*) FROM transactions WHERE business_id = :b"),
                                {"b": bid})).scalar_one() == 0
        assert (await c.execute(text("SELECT count(*) FROM journal_lines WHERE business_id = :b"),
                                {"b": bid})).scalar_one() == 0
        # audit trail kept, detached from the identity
        assert (await c.execute(text("SELECT count(*) FROM audit_logs WHERE action = 'account.purged'"))).scalar_one() == 1
        assert (await c.execute(text("SELECT count(*) FROM audit_logs WHERE action = 'account.deletion_requested' "
                                     "AND actor_user_id IS NULL"))).scalar_one() >= 1
    # another tenant is untouched
    assert (await client2.get(f"{base2}/transactions")).json()["total"] == 1
    assert (await client.login(identifier="del@example.com")).status_code == 401


async def test_deletion_revokes_share_links(client, client2, migrator_engine):
    from tests.test_phase5 import login, make_org, make_user, passport_owner, share

    org = await make_org(migrator_engine, "financier", ["org_access"], name="صندوق ب")
    await make_user(migrator_engine, "finb@example.com", "financier", org)
    base = await passport_owner(client, email="sharedel@example.com")
    await login(client2, "finb@example.com")
    g, token, _ = await share(client, base, org)
    assert (await client2.post(f"{V1}/financier/open", json={"token": token})).status_code == 200
    r = await client.post(f"{V1}/auth/me/delete", json={"password": STRONG_PW, "confirm": "DELETE"})
    assert r.status_code == 200 and r.json()["share_links_revoked"] == 1
    assert (await client2.post(f"{V1}/financier/open", json={"token": token})).status_code in (403, 404, 410)
    assert (await client2.get(f"{V1}/financier/profiles/{g['id']}")).status_code in (403, 404, 410)


async def test_shared_demo_accounts_cannot_be_deleted_or_repassworded(client, migrator_engine):
    await owner(client, "demo-like@example.com")
    async with migrator_engine.begin() as c:
        await c.execute(text("UPDATE users SET is_demo = true WHERE email = 'demo-like@example.com'"))
    r = await client.post(f"{V1}/auth/password", json={"current_password": STRONG_PW, "new_password": NEW_PW})
    assert r.status_code == 403 and r.json()["error"]["code"] == "demo_account_protected"
    r = await client.post(f"{V1}/auth/me/delete", json={"password": STRONG_PW, "confirm": "DELETE"})
    assert r.status_code == 403 and r.json()["error"]["code"] == "demo_account_protected"


# ------------------------------------------------------------------------------------------- API errors
async def test_errors_use_one_bilingual_envelope_and_never_leak_internals(client, monkeypatch):
    import httpx

    from app.finance import reports
    from app.main import app

    base, _ = await owner(client, "errors@example.com")

    def env(r):
        e = r.json()["error"]
        assert set(e) >= {"code", "message_ar", "message_en"} and e["message_ar"] and e["message_en"]
        return e["code"]

    assert (await client.get(f"{V1}/does-not-exist")).status_code == 404
    assert env(await client.get(f"{V1}/does-not-exist")) == "not_found"
    r = await client.post(f"{base}/transactions", content=b"{not json", headers={"content-type": "application/json"})
    assert r.status_code == 422 and env(r) == "validation_error"
    r = await client.get(f"{V1}/businesses/not-a-uuid/dashboard")
    assert r.status_code == 422 and env(r) == "validation_error"
    r = await client.get(f"{V1}/businesses/{uuid.uuid4()}/dashboard")
    assert r.status_code == 404                                   # someone else's / unknown business: not revealed
    r = await client.delete(f"{base}/dashboard")
    assert r.status_code == 405

    async def boom(*a, **k):  # noqa: ANN002, ANN003
        raise RuntimeError("SECRET-INTERNAL-DETAIL /etc/passwd")
    monkeypatch.setattr(reports, "dashboard", boom)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app, raise_app_exceptions=False),
                                 base_url="http://testserver", cookies=client.cookies) as raw:
        r = await raw.get(f"{base}/dashboard?period=month")
    assert r.status_code == 500 and env(r) == "internal_error"
    assert "SECRET" not in r.text and "Traceback" not in r.text and "RuntimeError" not in r.text
