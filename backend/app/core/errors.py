"""Uniform error envelope: {"error": {"code", "message_ar", "message_en", "details"}}."""

from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.core.logging import log


class AppError(Exception):
    def __init__(self, status: int, code: str, message_ar: str, message_en: str, details: Any = None):
        self.status, self.code, self.message_ar, self.message_en, self.details = (
            status, code, message_ar, message_en, details)


def _body(code: str, ar: str, en: str, details: Any = None) -> dict:
    return {"error": {"code": code, "message_ar": ar, "message_en": en, "details": details}}


_HTTP_MESSAGES = {
    401: ("unauthorized", "يجب تسجيل الدخول", "Authentication required"),
    403: ("forbidden", "ليست لديك صلاحية لهذا الإجراء", "You do not have permission"),
    404: ("not_found", "غير موجود", "Not found"),
    405: ("method_not_allowed", "طريقة غير مسموحة", "Method not allowed"),
    429: ("rate_limited", "محاولات كثيرة، حاول بعد قليل", "Too many requests, try again shortly"),
}


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(AppError)
    async def _app_error(_: Request, exc: AppError):
        return JSONResponse(_body(exc.code, exc.message_ar, exc.message_en, exc.details), status_code=exc.status)

    @app.exception_handler(StarletteHTTPException)
    async def _http(_: Request, exc: StarletteHTTPException):
        code, ar, en = _HTTP_MESSAGES.get(exc.status_code, ("http_error", "حدث خطأ", str(exc.detail)))
        return JSONResponse(_body(code, ar, en), status_code=exc.status_code, headers=exc.headers)

    @app.exception_handler(RequestValidationError)
    async def _validation(_: Request, exc: RequestValidationError):
        details = [{"field": ".".join(str(p) for p in e["loc"][1:]), "type": e["type"], "msg": e["msg"]}
                   for e in exc.errors()]
        return JSONResponse(_body("validation_error", "بعض البيانات غير صحيحة", "Some fields are invalid",
                                  details), status_code=422)

    @app.exception_handler(Exception)
    async def _unhandled(request: Request, exc: Exception):
        log.error("unhandled_error", path=request.url.path, error_type=type(exc).__name__)
        return JSONResponse(_body("internal_error", "حدث خطأ غير متوقع", "Unexpected error"), status_code=500)
