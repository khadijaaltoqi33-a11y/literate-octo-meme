import uuid
from datetime import UTC, datetime, timedelta

from fastapi import Request, Response
from sqlalchemy import or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit.service import audit
from app.auth.schemas import LoginIn, MembershipOut, RegisterIn, UserOut, normalize_phone
from app.core.config import get_settings
from app.core.db import apply_tenant_now, set_tenant
from app.core.errors import AppError
from app.core.http import ACCESS_COOKIE, CSRF_COOKIE, REFRESH_COOKIE, client_ip
from app.core.logging import log
from app.core.security import (
    create_access_token,
    hash_ip,
    hash_password,
    needs_rehash,
    new_opaque_token,
    password_problems,
    sha256,
    verify_password,
)
from app.models import AuditLog, Business, BusinessMember, ConsentRecord, RefreshToken, User

TERMS_VERSION = "2026-12"
REUSE_GRACE_SECONDS = 20

INVALID_CREDENTIALS = AppError(401, "invalid_credentials", "البريد/الهاتف أو كلمة المرور غير صحيحة",
                               "Incorrect email/phone or password")


def _now() -> datetime:
    return datetime.now(UTC)


# ---------- cookies ----------
def set_auth_cookies(response: Response, access: str, refresh: str) -> None:
    s = get_settings()
    common = {"httponly": True, "secure": s.cookie_secure, "samesite": "lax", "path": "/"}
    response.set_cookie(ACCESS_COOKIE, access, max_age=s.access_token_minutes * 60, **common)
    response.set_cookie(REFRESH_COOKIE, refresh, max_age=s.refresh_token_days * 86400, **common)
    set_csrf_cookie(response)


def set_csrf_cookie(response: Response) -> str:
    token = new_opaque_token()
    response.set_cookie(CSRF_COOKIE, token, httponly=False, secure=get_settings().cookie_secure,
                        samesite="lax", path="/", max_age=get_settings().refresh_token_days * 86400)
    return token


def clear_auth_cookies(response: Response) -> None:
    for name in (ACCESS_COOKIE, REFRESH_COOKIE):
        response.delete_cookie(name, path="/")


# ---------- sessions ----------
async def issue_session(db: AsyncSession, user: User, request: Request, response: Response,
                        family_id: uuid.UUID | None = None) -> RefreshToken:
    raw = new_opaque_token()
    rt = RefreshToken(user_id=user.id, token_hash=sha256(raw), family_id=family_id or uuid.uuid4(),
                      created_at=_now(), expires_at=_now() + timedelta(days=get_settings().refresh_token_days),
                      user_agent=(request.headers.get("user-agent") or "")[:255],
                      ip_hash=hash_ip(client_ip(request)))
    db.add(rt)
    await db.flush()
    access, _ = create_access_token(user.id, user.role)
    set_auth_cookies(response, access, raw)
    return rt


async def register(db: AsyncSession, data: RegisterIn, request: Request, response: Response) -> User:
    problems = password_problems(data.password, email=data.email, name=data.full_name)
    if problems:
        raise AppError(422, "weak_password", "كلمة المرور ضعيفة: 10 أحرف على الأقل وغير شائعة",
                       "Weak password: at least 10 characters and not common", problems)
    user = User(id=uuid.uuid4(), full_name=data.full_name, email=data.email, phone=data.phone,
                password_hash=hash_password(data.password), role="owner", locale=data.locale)
    set_tenant(db, user_id=user.id)
    db.add(user)
    try:
        await db.flush()
    except IntegrityError:
        await db.rollback()
        raise AppError(409, "account_exists", "يوجد حساب مسجل بهذا البريد أو الهاتف",
                       "An account with this email or phone already exists") from None
    ip = hash_ip(client_ip(request))
    for ctype in ("terms", "privacy"):
        db.add(ConsentRecord(user_id=user.id, consent_type=ctype, version=TERMS_VERSION, granted=True, ip_hash=ip))
    await issue_session(db, user, request, response)
    await audit(db, "auth.register", request=request, actor_user_id=user.id, target_type="user",
                target_id=str(user.id))
    await db.commit()
    log.info("user_registered", user_id=str(user.id))
    return user


async def find_user_by_identifier(db: AsyncSession, identifier: str) -> User | None:
    ident = identifier.strip()
    if "@" in ident:
        return (await db.execute(select(User).where(User.email == ident.lower()))).scalar_one_or_none()
    try:
        phone = normalize_phone(ident)
    except ValueError:
        return None
    return (await db.execute(select(User).where(User.phone == phone))).scalar_one_or_none()


async def login(db: AsyncSession, data: LoginIn, request: Request, response: Response) -> User:
    s = get_settings()
    user = await find_user_by_identifier(db, data.identifier)
    ok = verify_password(user.password_hash if user else None, data.password)
    if user is None:
        await audit(db, "auth.login_failed", request=request, meta={"reason": "unknown_identifier"})
        await db.commit()
        raise INVALID_CREDENTIALS
    set_tenant(db, user_id=user.id)
    await apply_tenant_now(db)
    if user.locked_until and user.locked_until > _now():
        await audit(db, "auth.login_blocked", request=request, actor_user_id=user.id, meta={"reason": "locked"})
        await db.commit()
        raise AppError(423, "account_locked", "تم إيقاف الدخول مؤقتاً بعد محاولات فاشلة، حاول بعد 15 دقيقة",
                       "Too many failed attempts; try again in 15 minutes")
    if user.status == "pending_deletion" and ok:
        # signing in during the 7-day grace period cancels the deletion request (SECURITY.md §14)
        from app.auth.account import cancel_deletion_on_login
        await cancel_deletion_on_login(db, user, request)
    elif user.status != "active":
        raise INVALID_CREDENTIALS
    if not ok:
        user.failed_login_count += 1
        if user.failed_login_count >= s.max_failed_logins:
            user.locked_until = _now() + timedelta(minutes=s.lockout_minutes)
            user.failed_login_count = 0
            await audit(db, "security.account_locked", request=request, actor_user_id=user.id, actor_type="system")
        await audit(db, "auth.login_failed", request=request, actor_user_id=user.id, meta={"reason": "bad_password"})
        await db.commit()
        raise INVALID_CREDENTIALS
    user.failed_login_count, user.locked_until, user.last_login_at = 0, None, _now()
    if needs_rehash(user.password_hash):
        user.password_hash = hash_password(data.password)
    await issue_session(db, user, request, response)
    await audit(db, "auth.login", request=request, actor_user_id=user.id)
    await db.commit()
    return user


async def refresh(db: AsyncSession, raw: str | None, request: Request, response: Response) -> User:
    unauthorized = AppError(401, "session_expired", "انتهت الجلسة، سجّل الدخول من جديد",
                            "Session expired, please sign in again")
    if not raw:
        raise unauthorized
    rt = (await db.execute(select(RefreshToken).where(RefreshToken.token_hash == sha256(raw))
                           .with_for_update())).scalar_one_or_none()
    if rt is None:
        raise unauthorized
    if rt.revoked_at is not None:
        if rt.replaced_by and (_now() - rt.revoked_at).total_seconds() < REUSE_GRACE_SECONDS:
            raise AppError(409, "refresh_race", "جاري تحديث الجلسة", "Session refresh already in progress")
        # Reuse of a rotated token: likely theft. Revoke the whole family.
        await db.execute(update(RefreshToken).where(RefreshToken.family_id == rt.family_id,
                                                    RefreshToken.revoked_at.is_(None)).values(revoked_at=_now()))
        set_tenant(db, user_id=rt.user_id)
        await apply_tenant_now(db)
        await audit(db, "security.refresh_token_reuse", request=request, actor_user_id=rt.user_id,
                    actor_type="system", meta={"family_id": str(rt.family_id)})
        await db.commit()
        clear_auth_cookies(response)
        raise unauthorized
    if rt.expires_at <= _now():
        raise unauthorized
    user = await db.get(User, rt.user_id)
    if user is None or user.status != "active":
        raise unauthorized
    new_rt = await issue_session(db, user, request, response, family_id=rt.family_id)
    rt.revoked_at, rt.replaced_by = _now(), new_rt.id
    await db.commit()
    return user


async def logout(db: AsyncSession, raw: str | None, user_id: uuid.UUID | None, request: Request,
                 response: Response) -> None:
    if raw:
        rt = (await db.execute(select(RefreshToken).where(RefreshToken.token_hash == sha256(raw)))).scalar_one_or_none()
        if rt and rt.revoked_at is None:
            rt.revoked_at = _now()
            user_id = user_id or rt.user_id
    if user_id:
        set_tenant(db, user_id=user_id)
        await apply_tenant_now(db)
        await audit(db, "auth.logout", request=request, actor_user_id=user_id)
    await db.commit()
    clear_auth_cookies(response)


async def build_me(db: AsyncSession, user: User) -> UserOut:
    set_tenant(db, user_id=user.id)
    await db.commit()  # start a fresh transaction with tenant context applied
    rows = (await db.execute(
        select(Business, BusinessMember.member_role)
        .join(BusinessMember, BusinessMember.business_id == Business.id)
        .where(BusinessMember.user_id == user.id).order_by(Business.created_at)
    )).all()
    return UserOut(
        id=user.id, full_name=user.full_name, email=user.email, phone=user.phone, role=user.role,
        locale=user.locale, is_demo=user.is_demo,
        businesses=[MembershipOut(business_id=b.id, name=b.name, member_role=r, is_demo=b.is_demo,
                                  onboarding_completed=b.onboarding_completed_at is not None) for b, r in rows])


async def recent_activity(db: AsyncSession, user: User, limit: int = 10) -> list[AuditLog]:
    set_tenant(db, user_id=user.id)
    await db.commit()
    return list((await db.execute(select(AuditLog).where(AuditLog.actor_user_id == user.id)
                                  .order_by(AuditLog.occurred_at.desc()).limit(limit))).scalars())


__all__ = ["register", "login", "refresh", "logout", "build_me", "or_"]
