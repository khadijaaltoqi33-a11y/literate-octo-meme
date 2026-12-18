"""Account rights (SECURITY.md §14): change password, export everything, delete the account.

Deletion has a 7-day grace period. The request ends every session and revokes every active share link at once.
Signing in again during the grace period cancels it. After the grace period, `purge_due_accounts` (a job,
run with the migrator role) removes the user's businesses, including the append-only ledger, and the user row.
Audit logs stay but lose the identity link (actor_user_id becomes NULL).
"""

from __future__ import annotations

import io
import json
import uuid
import zipfile
from datetime import UTC, date, datetime, timedelta

from fastapi import Request, Response
from sqlalchemy import select, text, update
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from app.audit.service import audit
from app.core.config import get_settings
from app.core.db import apply_tenant_now, set_tenant
from app.core.errors import AppError
from app.core.security import hash_password, password_problems, verify_password
from app.models import (
    AuditLog,
    Business,
    BusinessLogo,
    BusinessMember,
    ConsentRecord,
    Party,
    Product,
    RefreshToken,
    ShareGrant,
    User,
)

GRACE_DAYS = 7
DEMO_PROTECTED = AppError(403, "demo_account_protected", "الحسابات التجريبية المشتركة لا يمكن تغيير كلمة مرورها أو حذفها",
                          "Shared demo accounts cannot change their password or be deleted")
WRONG_PASSWORD = AppError(403, "wrong_password", "كلمة المرور الحالية غير صحيحة", "Current password is incorrect")


def _now() -> datetime:
    return datetime.now(UTC)


async def _revoke_sessions(db: AsyncSession, user_id: uuid.UUID) -> None:
    await db.execute(update(RefreshToken).where(RefreshToken.user_id == user_id, RefreshToken.revoked_at.is_(None))
                     .values(revoked_at=_now()))


async def _owned_business_ids(db: AsyncSession, user: User) -> list[uuid.UUID]:
    set_tenant(db, user_id=user.id)
    await apply_tenant_now(db)
    return list((await db.execute(select(BusinessMember.business_id).where(
        BusinessMember.user_id == user.id, BusinessMember.member_role == "owner"))).scalars())


# ------------------------------------------------------------------------------------------- password
async def change_password(db: AsyncSession, user: User, current: str, new: str, request: Request,
                          response: Response) -> None:
    from app.auth.service import issue_session

    user = await db.merge(user)
    if user.is_demo:
        raise DEMO_PROTECTED
    if not verify_password(user.password_hash, current):
        await audit(db, "auth.password_change_failed", request=request, actor_user_id=user.id)
        await db.commit()
        raise WRONG_PASSWORD
    problems = password_problems(new, email=user.email, name=user.full_name)
    if verify_password(user.password_hash, new):
        problems.append("same_as_current")
    if problems:
        raise AppError(422, "weak_password", "كلمة المرور الجديدة لا تستوفي الشروط", "The new password is not acceptable",
                       {"problems": problems})
    user.password_hash = hash_password(new)
    await _revoke_sessions(db, user.id)          # every other device is signed out
    await issue_session(db, user, request, response)
    await audit(db, "auth.password_changed", request=request, actor_user_id=user.id)
    await db.commit()


# --------------------------------------------------------------------------------------------- export
def _j(v):  # noqa: ANN001, ANN202
    if isinstance(v, (datetime, date)):
        return v.isoformat()
    if isinstance(v, uuid.UUID):
        return str(v)
    return v


def _cols(obj, names: list[str]) -> dict:  # noqa: ANN001
    return {n: _j(getattr(obj, n)) for n in names}


async def export_account(db: AsyncSession, user: User, request: Request) -> bytes:
    """ZIP: account.json + for each business: business.json, transactions.csv, products.json, parties.json,
    consents.json. Read through the app role under RLS (the same access the owner already has)."""
    from app.finance import io as fio
    from app.finance import transactions as tsvc
    from app.finance.deps import open_business

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("account.json", json.dumps({
            "exported_at": _now().isoformat(), "format": "dafter-export-v1",
            "user": _cols(user, ["id", "email", "phone", "full_name", "role", "locale", "created_at", "last_login_at"]),
        }, ensure_ascii=False, indent=2))
        for bid in await _owned_business_ids(db, user):
            ctx = await open_business(db, user, bid, request)
            b = await db.get(Business, bid)
            folder = f"business-{bid}/"
            z.writestr(folder + "business.json", json.dumps(
                _cols(b, ["id", "name", "category", "wilayat", "currency", "is_demo", "created_at"]),
                ensure_ascii=False, indent=2))
            rows = await tsvc.iter_all(ctx, tsvc.TxnFilters())
            z.writestr(folder + "transactions.csv", fio.to_csv(rows, user.locale or "ar"))
            prods = (await db.execute(select(Product).where(Product.business_id == bid))).scalars().all()
            z.writestr(folder + "products.json", json.dumps(
                [_cols(p, ["id", "name", "category", "price_baisa", "unit_cost_baisa", "archived_at"]) for p in prods],
                ensure_ascii=False, indent=2))
            parties = (await db.execute(select(Party).where(Party.business_id == bid))).scalars().all()
            z.writestr(folder + "parties.json", json.dumps(
                [_cols(p, ["id", "name", "kind", "phone", "created_at"]) for p in parties], ensure_ascii=False, indent=2))
            cons = (await db.execute(select(ConsentRecord).where(ConsentRecord.business_id == bid))).scalars().all()
            z.writestr(folder + "consents.json", json.dumps(
                [_cols(c, ["consent_type", "version", "granted", "subject_id", "created_at"]) for c in cons],
                ensure_ascii=False, indent=2))
            if (logo := await db.get(BusinessLogo, bid)) is not None:   # as stored: re-encoded WebP
                z.writestr(folder + "logo.webp", logo.content)
    set_tenant(db, user_id=user.id)
    await audit(db, "account.exported", request=request, actor_user_id=user.id)
    await db.commit()
    return buf.getvalue()


# ------------------------------------------------------------------------------------------- deletion
async def request_deletion(db: AsyncSession, user: User, password: str, request: Request, response: Response) -> dict:
    from app.auth.service import clear_auth_cookies

    user = await db.merge(user)
    if user.is_demo:
        raise DEMO_PROTECTED
    if not verify_password(user.password_hash, password):
        await audit(db, "account.deletion_failed", request=request, actor_user_id=user.id)
        await db.commit()
        raise WRONG_PASSWORD
    if user.role == "admin":
        raise AppError(409, "admin_cannot_self_delete", "لا يمكن لمدير النظام حذف حسابه بنفسه",
                       "An administrator cannot delete their own account")
    bids = await _owned_business_ids(db, user)
    revoked = 0
    for bid in bids:                       # share links stop working immediately
        set_tenant(db, user_id=user.id, business_id=bid)
        await apply_tenant_now(db)
        res = await db.execute(update(ShareGrant).where(ShareGrant.business_id == bid, ShareGrant.revoked_at.is_(None))
                               .values(revoked_at=_now(), revoked_by=user.id))
        revoked += res.rowcount or 0
    set_tenant(db, user_id=user.id)
    await apply_tenant_now(db)
    user.status, user.deletion_requested_at = "pending_deletion", _now()
    await _revoke_sessions(db, user.id)
    purge_after = user.deletion_requested_at + timedelta(days=GRACE_DAYS)
    await audit(db, "account.deletion_requested", request=request, actor_user_id=user.id,
                meta={"businesses": len(bids), "share_links_revoked": revoked, "purge_after": purge_after.isoformat()})
    await db.commit()
    clear_auth_cookies(response)
    return {"status": "pending_deletion", "purge_after": purge_after.isoformat(), "share_links_revoked": revoked}


async def cancel_deletion_on_login(db: AsyncSession, user: User, request: Request) -> None:
    user.status, user.deletion_requested_at = "active", None
    await audit(db, "account.deletion_cancelled", request=request, actor_user_id=user.id)


# ---------------------------------------------------------------------------------------------- purge
FINANCE_TABLES = ["payment_allocations", "payments", "open_items", "journal_lines", "journal_entries",
                  "transaction_items", "transactions", "product_aliases", "products", "parties", "categories", "accounts"]
ACTIVITY_TABLES = ["share_access_log", "info_requests", "share_grants", "passports", "ai_tool_executions",
                   "ai_pending_actions", "ai_messages", "ai_conversations", "notifications", "recommendations",
                   "monitor_settings", "subscriptions"]


async def purge_due_accounts(now: datetime | None = None, *, grace_days: int = GRACE_DAYS) -> list[str]:
    """Delete accounts whose grace period has ended. Uses the migrator role: the ledger is append-only for the app
    role, and only an explicit `app.allow_purge` maintenance session may delete it."""
    cutoff = (now or _now()) - timedelta(days=grace_days)
    eng = create_async_engine(get_settings().dsn("migrator"))
    done: list[str] = []
    try:
        async with eng.begin() as c:
            users = (await c.execute(text(
                "SELECT id FROM users WHERE status = 'pending_deletion' AND deletion_requested_at <= :cut"),
                {"cut": cutoff})).scalars().all()
            for uid in users:
                # businesses where this user is the only owner
                bids = (await c.execute(text(
                    "SELECT m.business_id FROM business_members m WHERE m.user_id = :u AND m.member_role = 'owner' "
                    "AND NOT EXISTS (SELECT 1 FROM business_members o WHERE o.business_id = m.business_id "
                    "AND o.user_id <> :u AND o.member_role = 'owner')"), {"u": uid})).scalars().all()
                await c.execute(text("SELECT set_config('app.allow_purge', 'on', true)"))
                p = {"ids": list(bids)}
                if bids:
                    for t in ACTIVITY_TABLES + FINANCE_TABLES:
                        await c.execute(text(f"DELETE FROM {t} WHERE business_id = ANY(:ids)"), p)  # noqa: S608 - constant names
                    await c.execute(text("DELETE FROM businesses WHERE id = ANY(:ids)"), p)
                await c.execute(text("DELETE FROM users WHERE id = :u"), {"u": uid})
                await c.execute(text(
                    "INSERT INTO audit_logs (id, occurred_at, actor_type, action, target_type, metadata) "
                    "VALUES (:i, now(), 'system', 'account.purged', 'user', CAST(:m AS jsonb))"),
                    {"i": uuid.uuid4(), "m": json.dumps({"businesses_deleted": len(bids)})})
                done.append(str(uid))
    finally:
        await eng.dispose()
    return done


async def audit_rows_for(db: AsyncSession, user_id: uuid.UUID) -> int:   # used by tests
    return len((await db.execute(select(AuditLog.id).where(AuditLog.actor_user_id == user_id))).scalars().all())


if __name__ == "__main__":  # python -m app.auth.account purge
    import asyncio
    import sys

    if sys.argv[1:] == ["purge"]:
        print(asyncio.run(purge_due_accounts()))   # noqa: T201
