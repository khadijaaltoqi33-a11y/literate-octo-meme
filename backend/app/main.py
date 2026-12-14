import asyncio
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from slowapi.errors import RateLimitExceeded
from slowapi.middleware import SlowAPIMiddleware
from sqlalchemy import text
from starlette.requests import Request
from starlette.responses import JSONResponse

from app import portals
from app.admin.router import router as admin_router
from app.ai.router import router as ai_router
from app.ai.router import status_router as ai_status_router
from app.auth.router import router as auth_router
from app.businesses.router import router as businesses_router
from app.core.config import get_settings
from app.core.db import dispose_engine, get_sessionmaker
from app.core.errors import install_error_handlers
from app.core.http import BodySizeLimitMiddleware, CSRFMiddleware, RequestContextMiddleware
from app.core.logging import configure_logging, log
from app.core.ratelimit import limiter
from app.demo.router import router as demo_router
from app.econ.router import router as econ_router
from app.finance.router import router as finance_router
from app.intel.router import router as intel_router
from app.passport.router import financier_router, verify_router
from app.passport.router import router as passport_router
from app.platform.router import router as platform_router


@asynccontextmanager
async def lifespan(_: FastAPI):
    configure_logging()
    log.info("startup", env=get_settings().app_env)
    task = None
    if get_settings().scheduler_enabled:
        from app.intel.jobs import scheduler_loop
        task = asyncio.create_task(scheduler_loop())
    yield
    if task:
        task.cancel()
    await dispose_engine()


def create_app() -> FastAPI:
    s = get_settings()
    app = FastAPI(title=s.app_name, version="0.1.0", lifespan=lifespan,
                  docs_url="/api/docs" if s.app_env != "production" else None,
                  openapi_url="/api/openapi.json" if s.app_env != "production" else None)
    app.state.limiter = limiter

    async def _rate_limited(request: Request, exc: RateLimitExceeded):
        log.warning("rate_limited", path=request.url.path)
        return JSONResponse({"error": {"code": "rate_limited", "message_ar": "محاولات كثيرة، حاول بعد دقيقة",
                                       "message_en": "Too many requests, try again in a minute",
                                       "details": None}}, status_code=429)

    app.add_exception_handler(RateLimitExceeded, _rate_limited)
    install_error_handlers(app)
    # Order: last added runs first.
    app.add_middleware(SlowAPIMiddleware)
    app.add_middleware(CSRFMiddleware)
    app.add_middleware(CORSMiddleware, allow_origins=s.cors_origin_list, allow_credentials=True,
                       allow_methods=["GET", "POST", "PATCH", "DELETE"],
                       allow_headers=["content-type", "x-csrf-token", "x-request-id"])
    app.add_middleware(RequestContextMiddleware)
    app.add_middleware(BodySizeLimitMiddleware)   # outermost: refuse oversized bodies before anything reads them

    @app.get("/health", tags=["health"])
    async def health() -> dict:
        return {"status": "ok"}

    @app.get("/health/ready", tags=["health"])
    async def ready() -> JSONResponse:
        try:
            async with get_sessionmaker()() as db:
                await db.execute(text("SELECT 1"))
                version = (await db.execute(text("SELECT version_num FROM alembic_version"))).scalar_one_or_none()
            return JSONResponse({"status": "ok", "database": "ok", "migration": version})
        except Exception as e:  # noqa: BLE001
            log.error("readiness_failed", error_type=type(e).__name__)
            return JSONResponse({"status": "degraded", "database": "unavailable"}, status_code=503)

    app.include_router(auth_router)
    app.include_router(businesses_router)
    app.include_router(finance_router)
    app.include_router(ai_router)
    app.include_router(ai_status_router)
    app.include_router(intel_router)
    app.include_router(platform_router)
    app.include_router(passport_router)
    app.include_router(financier_router)
    app.include_router(verify_router)
    app.include_router(econ_router)
    app.include_router(admin_router)
    app.include_router(portals.router)
    app.include_router(demo_router)
    return app


app = create_app()
