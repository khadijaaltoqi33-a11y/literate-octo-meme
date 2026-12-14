import uuid
from collections.abc import Callable

import jwt
from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_db, set_tenant
from app.core.errors import AppError
from app.core.http import ACCESS_COOKIE
from app.core.security import decode_access_token
from app.models import User

UNAUTHENTICATED = AppError(401, "unauthenticated", "يجب تسجيل الدخول", "Authentication required")
FORBIDDEN = AppError(403, "forbidden", "ليست لديك صلاحية لهذا الإجراء", "You do not have permission")


async def get_current_user(request: Request, db: AsyncSession = Depends(get_db)) -> User:
    token = request.cookies.get(ACCESS_COOKIE)
    if not token:
        raise UNAUTHENTICATED
    try:
        claims = decode_access_token(token)
        user_id = uuid.UUID(claims["sub"])
    except (jwt.PyJWTError, ValueError, KeyError):
        raise AppError(401, "token_invalid", "انتهت الجلسة", "Session expired") from None
    user = await db.get(User, user_id)
    if user is None or user.status != "active":
        raise UNAUTHENTICATED
    set_tenant(db, user_id=user.id)
    await db.commit()  # end the lookup transaction; next one carries tenant context
    request.state.user_id = user.id
    return user


def require_roles(*roles: str) -> Callable:
    async def _dep(request: Request, user: User = Depends(get_current_user),
                   db: AsyncSession = Depends(get_db)) -> User:
        if user.role not in roles:
            # a signed-in user reaching a portal of another role is a security-relevant event: audit it
            from app.audit.service import audit
            await audit(db, "security.forbidden_role", request=request, actor_user_id=user.id, target_type="route",
                        target_id=request.url.path[:64], meta={"role": user.role, "required": list(roles)})
            await db.commit()
            raise FORBIDDEN
        return user
    return _dep
