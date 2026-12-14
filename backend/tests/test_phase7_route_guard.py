"""Phase 7: every API route either requires a signed-in user or is on an explicit, reviewed public list.

Walks the real route table (so a new endpoint without an auth dependency fails this test) and calls each
route anonymously, with a valid CSRF token so the CSRF check cannot mask a missing auth check.
"""
import uuid

from app.main import app

# Reviewed public endpoints and why they are public.
PUBLIC = {
    ("GET", "/api/v1/auth/csrf"),        # issues the double-submit token
    ("POST", "/api/v1/auth/register"),
    ("POST", "/api/v1/auth/login"),
    ("POST", "/api/v1/auth/refresh"),    # authenticated by the refresh cookie itself
    ("POST", "/api/v1/auth/logout"),     # idempotent: clears cookies
    ("GET", "/api/v1/demo/status"),      # says whether the guided demo is enabled; no data
    ("POST", "/api/v1/demo/start"),      # only works with DEMO_MODE=true, never in production
    ("GET", "/api/v1/plans"),            # illustrative public price list
    ("GET", "/api/v1/flags"),            # public feature flags
}
PUBLIC_PREFIXES = ("/health", "/api/v1/verify")  # liveness; signed-document checks by token


def _routes():
    # the OpenAPI document is generated from the live route table, including every included router
    for path, ops in app.openapi()["paths"].items():
        for m in ops:
            if m in {"get", "post", "put", "patch", "delete"}:
                yield m.upper(), path


def _fill(path: str) -> str:
    out = path
    while "{" in out:
        a, b = out.index("{"), out.index("}")
        out = out[:a] + str(uuid.uuid4()) + out[b + 1:]
    return out


async def test_every_non_public_route_rejects_anonymous_callers(client):
    await client.csrf()
    routes = list(_routes())
    assert len(routes) > 80  # the walk really covers the API
    unexpected = []
    for method, path in routes:
        public = (method, path) in PUBLIC or path.startswith(PUBLIC_PREFIXES)
        r = await client.request(method, _fill(path), json={} if method in {"POST", "PUT", "PATCH"} else None)
        assert r.status_code < 500, (method, path, r.status_code)
        if not public and r.status_code not in (401, 403):
            unexpected.append((method, path, r.status_code))
    assert unexpected == []


def test_public_list_has_no_stale_entries():
    have = set(_routes())
    assert PUBLIC <= have, PUBLIC - have
