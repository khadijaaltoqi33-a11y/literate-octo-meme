from sqlalchemy import text

from app.auth import service as auth_service
from tests.conftest import STRONG_PW


def _set_cookie_headers(r):
    return r.headers.get_list("set-cookie")


async def test_register_sets_secure_cookies_and_hashes_password(client, migrator_engine):
    r = await client.register()
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["role"] == "owner" and body["businesses"] == [] and body["is_demo"] is False
    cookies = {c.split("=")[0]: c for c in _set_cookie_headers(r)}
    for name in ("dafter_at", "dafter_rt"):
        assert "HttpOnly" in cookies[name] and "SameSite=lax" in cookies[name]
    assert "HttpOnly" not in cookies["dafter_csrf"]  # must be readable by the SPA for double-submit
    async with migrator_engine.connect() as c:
        h = (await c.execute(text("SELECT password_hash FROM users WHERE email='salem@example.com'"))).scalar_one()
        consents = (await c.execute(text("SELECT consent_type FROM consent_records ORDER BY 1"))).scalars().all()
        actions = (await c.execute(text("SELECT action FROM audit_logs"))).scalars().all()
    assert h.startswith("$argon2id$") and STRONG_PW not in h
    assert consents == ["privacy", "terms"]
    assert "auth.register" in actions


async def test_register_validation(client):
    assert (await client.register()).status_code == 201
    dup = await client.register()
    assert dup.status_code == 409 and dup.json()["error"]["code"] == "account_exists"
    weak = await client.register(email="b@example.com", password="password123")
    assert weak.status_code == 422 and weak.json()["error"]["code"] == "weak_password"
    demo = await client.register(email="x@demo.dafter.example")
    assert demo.status_code == 422
    no_consent = await client.register(email="c@example.com", accept_terms=False)
    assert no_consent.status_code == 422
    no_ident = await client.register(email=None)
    assert no_ident.status_code == 422
    xss = await client.register(email="d@example.com", full_name="<script>alert(1)</script>")
    assert xss.status_code == 422


async def test_register_and_login_with_omani_phone(client):
    r = await client.register(email=None, phone="9123 4567")
    assert r.status_code == 201 and r.json()["phone"] == "+96891234567"
    assert (await client.login(identifier="+968 91234567")).status_code == 200
    assert (await client.login(identifier="٩١٢٣٤٥٦٧")).status_code == 200
    assert (await client.register(email=None, phone="12345")).status_code == 422


async def test_login_success_and_generic_failures(client, client2):
    await client.register()
    ok = await client2.login()
    assert ok.status_code == 200 and ok.json()["full_name"] == "سالم"
    wrong = await client2.login(password="Wrong-password-99")
    unknown = await client2.login(identifier="nobody@example.com")
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json()["error"] == unknown.json()["error"]  # no user enumeration


async def test_lockout_after_repeated_failures(client, client2):
    await client.register()
    for _ in range(5):
        client2.headers["x-forwarded-for"] = f"10.0.0.{_}"  # avoid the IP rate limit; test the account lock
        await client2.login(password="Wrong-password-99")
    client2.headers["x-forwarded-for"] = "10.0.0.99"
    locked = await client2.login()
    assert locked.status_code == 423 and locked.json()["error"]["code"] == "account_locked"


async def test_login_rate_limited(client):
    await client.register()
    codes = [(await client.login(password="Wrong-password-99")).status_code for _ in range(6)]
    assert codes[-1] == 429


async def test_protected_routes_require_auth(client):
    assert (await client.get("/api/v1/auth/me")).status_code == 401
    client.cookies.set("dafter_at", "garbage.token.value")
    r = await client.get("/api/v1/auth/me")
    assert r.status_code == 401 and r.json()["error"]["code"] == "token_invalid"
    assert (await client.get("/api/v1/businesses")).status_code == 401


async def test_me_and_logout(client):
    await client.register()
    assert (await client.get("/api/v1/auth/me")).status_code == 200
    old_rt = client.cookies.get("dafter_rt")
    out = await client.post("/api/v1/auth/logout")
    assert out.status_code == 204
    assert client.cookies.get("dafter_at") is None
    assert (await client.get("/api/v1/auth/me")).status_code == 401
    # the revoked refresh token cannot be used again
    client.cookies.set("dafter_rt", old_rt)
    assert (await client.post("/api/v1/auth/refresh")).status_code == 401


async def test_refresh_rotation_and_reuse_detection(client, monkeypatch):
    monkeypatch.setattr(auth_service, "REUSE_GRACE_SECONDS", 0)
    await client.register()
    first_rt = client.cookies.get("dafter_rt")
    r = await client.post("/api/v1/auth/refresh")
    assert r.status_code == 200
    second_rt = client.cookies.get("dafter_rt")
    assert second_rt and second_rt != first_rt
    # attacker replays the old token -> whole family revoked
    client.cookies.set("dafter_rt", first_rt)
    assert (await client.post("/api/v1/auth/refresh")).status_code == 401
    client.cookies.set("dafter_rt", second_rt)
    assert (await client.post("/api/v1/auth/refresh")).status_code == 401


async def test_csrf_and_origin_enforced(client):
    await client.csrf()
    client.auto_csrf = False
    good = client.headers.pop("x-csrf-token")
    r = await client.post("/api/v1/auth/login", json={"identifier": "a@b.co", "password": "x"})
    assert r.status_code == 403 and r.json()["error"]["code"] == "csrf_failed"
    client.headers["x-csrf-token"] = "forged"
    assert (await client.post("/api/v1/auth/login", json={"identifier": "a@b.co", "password": "x"})).status_code == 403
    client.headers["x-csrf-token"] = good
    r = await client.post("/api/v1/auth/login", json={"identifier": "a@b.co", "password": "x"},
                          headers={"origin": "https://evil.example"})
    assert r.status_code == 403 and r.json()["error"]["code"] == "bad_origin"


async def test_locale_update(client):
    await client.register()
    r = await client.patch("/api/v1/auth/me/locale", json={"locale": "en"})
    assert r.status_code == 200 and r.json()["locale"] == "en"
    assert (await client.patch("/api/v1/auth/me/locale", json={"locale": "fr"})).status_code == 422
