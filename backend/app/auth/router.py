from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit.service import audit
from app.auth import service
from app.auth.deps import get_current_user
from app.auth.schemas import LocaleIn, LoginIn, RegisterIn, UserOut
from app.core.config import get_settings
from app.core.db import get_db
from app.core.http import REFRESH_COOKIE
from app.core.ratelimit import limiter
from app.models import User

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])


@router.get("/csrf")
async def csrf(response: Response) -> dict:
    """Issue a CSRF token cookie (double-submit). The client echoes it in X-CSRF-Token."""
    return {"csrf_token": service.set_csrf_cookie(response)}


@router.post("/register", response_model=UserOut, status_code=201)
@limiter.limit(lambda: get_settings().register_rate_limit)
async def register(request: Request, response: Response, data: RegisterIn, db: AsyncSession = Depends(get_db)):
    user = await service.register(db, data, request, response)
    return await service.build_me(db, user)


@router.post("/login", response_model=UserOut)
@limiter.limit(lambda: get_settings().login_rate_limit)
async def login(request: Request, response: Response, data: LoginIn, db: AsyncSession = Depends(get_db)):
    user = await service.login(db, data, request, response)
    return await service.build_me(db, user)


@router.post("/refresh", response_model=UserOut)
@limiter.limit("30/minute")
async def refresh(request: Request, response: Response, db: AsyncSession = Depends(get_db)):
    user = await service.refresh(db, request.cookies.get(REFRESH_COOKIE), request, response)
    return await service.build_me(db, user)


@router.post("/logout", status_code=204)
async def logout(request: Request, response: Response, db: AsyncSession = Depends(get_db)):
    await service.logout(db, request.cookies.get(REFRESH_COOKIE), getattr(request.state, "user_id", None),
                         request, response)
    response.status_code = 204
    return response


@router.get("/me", response_model=UserOut)
async def me(user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    return await service.build_me(db, user)


@router.patch("/me/locale", response_model=UserOut)
async def set_locale(data: LocaleIn, request: Request, user: User = Depends(get_current_user),
                     db: AsyncSession = Depends(get_db)):
    user = await db.merge(user)
    user.locale = data.locale
    await audit(db, "user.locale_changed", request=request, actor_user_id=user.id, meta={"locale": data.locale})
    await db.commit()
    return await service.build_me(db, user)


@router.get("/me/activity")
async def my_activity(user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)) -> list[dict]:
    rows = await service.recent_activity(db, user)
    return [{"action": r.action, "occurred_at": r.occurred_at.isoformat()} for r in rows]
