from datetime import date

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit.service import audit
from app.auth import account, service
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


# ---------------------------------------------------------------------------------- account rights (§14)
class PasswordChangeIn(BaseModel):
    current_password: str = Field(min_length=1, max_length=128)
    new_password: str = Field(min_length=1, max_length=128)


class DeleteAccountIn(BaseModel):
    password: str = Field(min_length=1, max_length=128)
    confirm: str = Field(max_length=20)


@router.post("/password", status_code=204)
@limiter.limit("5/minute")
async def change_password(request: Request, response: Response, data: PasswordChangeIn,
                          user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    """Change the password. Every other session is signed out; this device gets a fresh session."""
    await account.change_password(db, user, data.current_password, data.new_password, request, response)
    response.status_code = 204
    return response


@router.get("/me/export")
@limiter.limit("5/minute")
async def export_me(request: Request, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    """Everything this account owns, as a ZIP (JSON + CSV)."""
    data = await account.export_account(db, user, request)
    name = f"dafter-export-{date.today().isoformat()}.zip"
    return Response(data, media_type="application/zip", headers={"content-disposition": f'attachment; filename="{name}"'})


@router.post("/me/delete")
@limiter.limit("3/minute")
async def delete_me(request: Request, response: Response, data: DeleteAccountIn,
                    user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)) -> dict:
    """Request deletion: sessions and share links end now; everything is purged after 7 days unless the owner
    signs in again. Requires the password and the word DELETE."""
    if data.confirm != "DELETE":
        from app.core.errors import AppError
        raise AppError(422, "confirmation_required", "اكتب DELETE لتأكيد حذف الحساب", "Type DELETE to confirm")
    return await account.request_deletion(db, user, data.password, request, response)
