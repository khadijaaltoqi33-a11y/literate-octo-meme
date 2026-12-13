"""Middleware: request id, security headers, CSRF (double-submit), and client-IP resolution."""

import uuid
from urllib.parse import urlparse

import structlog
from fastapi import Request
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware

from app.core.config import get_settings
from app.core.security import constant_time_equals

ACCESS_COOKIE = "dafter_at"
REFRESH_COOKIE = "dafter_rt"
CSRF_COOKIE = "dafter_csrf"
CSRF_HEADER = "x-csrf-token"
SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


def client_ip(request: Request) -> str:
    if get_settings().trust_proxy_headers:
        fwd = request.headers.get("x-forwarded-for")
        if fwd:
            return fwd.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


class RequestContextMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        rid = request.headers.get("x-request-id") or uuid.uuid4().hex
        if len(rid) > 64 or not rid.replace("-", "").isalnum():
            rid = uuid.uuid4().hex
        request.state.request_id = rid
        structlog.contextvars.bind_contextvars(request_id=rid, path=request.url.path)
        try:
            response = await call_next(request)
        finally:
            structlog.contextvars.clear_contextvars()
        response.headers["X-Request-ID"] = rid
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        response.headers["Cache-Control"] = "no-store"
        response.headers["Content-Security-Policy"] = "default-src 'none'; frame-ancestors 'none'"
        if get_settings().cookie_secure:
            response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
        return response


def _csrf_error(code: str) -> JSONResponse:
    return JSONResponse({"error": {"code": code, "message_ar": "انتهت صلاحية الصفحة، أعد المحاولة",
                                   "message_en": "Security check failed, please retry", "details": None}},
                        status_code=403)


class CSRFMiddleware(BaseHTTPMiddleware):
    """Every state-changing /api request must carry X-CSRF-Token equal to the dafter_csrf cookie,
    and (if present) an Origin from the allow-list."""

    async def dispatch(self, request: Request, call_next):
        if request.method not in SAFE_METHODS and request.url.path.startswith("/api/"):
            origin = request.headers.get("origin")
            if origin:
                allowed = {f"{urlparse(o).scheme}://{urlparse(o).netloc}" for o in get_settings().cors_origin_list}
                if origin not in allowed:
                    return _csrf_error("bad_origin")
            cookie = request.cookies.get(CSRF_COOKIE, "")
            header = request.headers.get(CSRF_HEADER, "")
            if not cookie or not header or not constant_time_equals(cookie, header):
                return _csrf_error("csrf_failed")
        return await call_next(request)
