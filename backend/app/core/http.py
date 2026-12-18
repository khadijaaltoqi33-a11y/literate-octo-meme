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
        if not response.headers.get("Cache-Control", "").startswith("private,"):
            response.headers["Cache-Control"] = "no-store"   # default; a route may opt into private (browser-only) caching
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


MAX_BODY_BYTES = 12 * 1024 * 1024   # above the largest accepted upload (10 MB audio)


class BodySizeLimitMiddleware:
    """Pure ASGI: refuse oversized request bodies before they are buffered or parsed (multipart included).

    Checks the declared Content-Length, and also counts streamed chunks (chunked uploads have no length)."""

    def __init__(self, app, max_bytes: int = MAX_BODY_BYTES) -> None:  # noqa: ANN001
        self.app, self.max_bytes = app, max_bytes

    async def __call__(self, scope, receive, send) -> None:  # noqa: ANN001
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        for k, v in scope.get("headers", []):
            if k == b"content-length":
                try:
                    too_big = int(v) > self.max_bytes
                except ValueError:
                    too_big = True
                if too_big:
                    return await _too_large(send)
        seen = 0

        async def limited_receive():  # noqa: ANN202
            nonlocal seen
            msg = await receive()
            if msg["type"] == "http.request":
                seen += len(msg.get("body", b""))
                if seen > self.max_bytes:
                    raise _BodyTooLarge
            return msg

        try:
            await self.app(scope, limited_receive, send)
        except _BodyTooLarge:
            await _too_large(send)


class _BodyTooLarge(Exception):
    pass


async def _too_large(send) -> None:  # noqa: ANN001
    body = (b'{"error":{"code":"payload_too_large","message_ar":"\xd8\xa7\xd9\x84\xd8\xb7\xd9\x84\xd8\xa8 '
            b'\xd9\x83\xd8\xa8\xd9\x8a\xd8\xb1 \xd8\xac\xd8\xaf\xd8\xa7\xd9\x8b","message_en":"Request body too large",'
            b'"details":null}}')
    await send({"type": "http.response.start", "status": 413,
                "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode())]})
    await send({"type": "http.response.body", "body": body})
