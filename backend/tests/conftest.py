import os
import subprocess
import sys
from pathlib import Path

os.environ["APP_ENV"] = "test"
os.environ.setdefault("COOKIE_SECURE", "false")

import httpx  # noqa: E402
import pytest  # noqa: E402
from sqlalchemy import text  # noqa: E402
from sqlalchemy.ext.asyncio import create_async_engine  # noqa: E402

from app.core.config import get_settings  # noqa: E402
from app.core.ratelimit import limiter  # noqa: E402
from app.main import app  # noqa: E402

BACKEND = Path(__file__).resolve().parents[1]
STRONG_PW = "Nakhal-Sunset-2026"


def pytest_sessionstart(session):
    assert get_settings().active_db_name.endswith("_test"), "tests must never run against a non-test database"
    env = {**os.environ, "APP_ENV": "test"}
    for args in (["downgrade", "base"], ["upgrade", "head"]):
        subprocess.run([sys.executable, "-m", "alembic", *args], cwd=BACKEND, env=env, check=True,  # noqa: S603
                       capture_output=True)


@pytest.fixture(scope="session")
async def migrator_engine():
    eng = create_async_engine(get_settings().dsn("migrator"))
    yield eng
    await eng.dispose()


@pytest.fixture(scope="session")
async def app_engine():
    eng = create_async_engine(get_settings().dsn("app"))
    yield eng
    await eng.dispose()


@pytest.fixture(scope="session")
async def platform_config(migrator_engine):
    """Feature flags and settings as seeded by the migrations. TRUNCATE users CASCADE empties them (their
    updated_by references users), so every test restores this baseline."""
    async with migrator_engine.connect() as c:
        flags = [dict(r) for r in (await c.execute(text("SELECT key, enabled, description_ar, description_en "
                                                        "FROM feature_flags"))).mappings()]
        settings = [dict(r) for r in (await c.execute(
            text("SELECT key, value::text AS value FROM app_settings"))).mappings()]
    assert flags and settings
    return flags, settings


@pytest.fixture(autouse=True)
async def clean_db(migrator_engine, platform_config):
    flags, settings = platform_config
    async with migrator_engine.begin() as c:
        await c.execute(text("TRUNCATE users, organizations, refresh_tokens, businesses, business_profiles, "
                             "business_members, audit_logs, consent_records, job_runs, feature_flags, app_settings "
                             "CASCADE"))
        await c.execute(text("INSERT INTO feature_flags (key, enabled, description_ar, description_en) "
                             "VALUES (:key, :enabled, :description_ar, :description_en)"), flags)
        await c.execute(text("INSERT INTO app_settings (key, value) VALUES (:key, CAST(:value AS jsonb))"), settings)
    limiter.reset()
    yield


class Client(httpx.AsyncClient):
    """Behaves like the SPA: echoes the (rotating) dafter_csrf cookie in X-CSRF-Token."""
    auto_csrf = True

    async def request(self, method, url, **kw):
        if self.auto_csrf and (tok := self.cookies.get("dafter_csrf")):
            self.headers["x-csrf-token"] = tok
        return await super().request(method, url, **kw)

    async def csrf(self) -> str:
        r = await self.get("/api/v1/auth/csrf")
        token = r.json()["csrf_token"]
        self.headers["x-csrf-token"] = token
        return token

    async def register(self, email="salem@example.com", password=STRONG_PW, **extra) -> httpx.Response:
        await self.csrf()
        body = {"full_name": "سالم", "email": email, "password": password, "accept_terms": True,
                "accept_privacy": True, **extra}
        return await self.post("/api/v1/auth/register", json=body)

    async def login(self, identifier="salem@example.com", password=STRONG_PW) -> httpx.Response:
        await self.csrf()
        return await self.post("/api/v1/auth/login", json={"identifier": identifier, "password": password})


@pytest.fixture
async def client():
    async with Client(transport=httpx.ASGITransport(app=app), base_url="http://testserver") as c:
        yield c


@pytest.fixture
async def client2():
    async with Client(transport=httpx.ASGITransport(app=app), base_url="http://testserver") as c:
        yield c


ONBOARDING = {
    "name": "حلويات الاختبار", "category": "sweets_bakery", "products_description": "حلوى وكيك",
    "wilayat": "ibra", "recording_method": "paper_notebook", "has_fixed_expenses": True,
    "fixed_expenses": [{"label": "غاز", "monthly_amount": "6.500"}, {"label": "إيجار", "monthly_amount": "15"}],
    "payment_methods": ["cash", "credit"], "aggregate_consent": True,
}
