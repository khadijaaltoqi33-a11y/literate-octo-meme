"""Business logos.

An uploaded file is never stored or served as sent: it must decode as PNG, JPEG or WebP within size and
pixel limits, and is then re-encoded to a WebP of at most 512 px. Re-encoding drops EXIF/GPS and any other
metadata and leaves no room for polyglot files (bytes that are also HTML/JS/PDF).
"""

import hashlib
import io
import uuid
import warnings

from fastapi import Request
from PIL import Image, ImageOps, UnidentifiedImageError
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit.service import audit
from app.core.db import set_tenant
from app.core.errors import AppError
from app.models import BusinessLogo, BusinessMember, User

MAX_UPLOAD_BYTES = 2 * 1024 * 1024
MAX_SOURCE_SIDE = 6000
MAX_SOURCE_PIXELS = 24_000_000
OUTPUT_SIDE = 512
OUTPUT_MAX_BYTES = 512 * 1024
ALLOWED_FORMATS = ("PNG", "JPEG", "WEBP")

NOT_FOUND = AppError(404, "business_not_found", "المشروع غير موجود", "Business not found")
NO_LOGO = AppError(404, "logo_not_found", "لا يوجد شعار لهذا المشروع", "This business has no logo")
TOO_LARGE = AppError(413, "logo_too_large", "حجم الصورة أكبر من 2 ميغابايت", "The image is larger than 2 MB")
BAD_IMAGE = AppError(422, "logo_invalid_image", "الملف ليس صورة PNG أو JPEG أو WebP صالحة",
                     "The file is not a valid PNG, JPEG or WebP image")
TOO_MANY_PIXELS = AppError(422, "logo_dimensions", "أبعاد الصورة كبيرة جدًا", "The image dimensions are too large")
OWNER_ONLY = AppError(403, "logo_owner_only", "صاحب المشروع فقط يمكنه تغيير الشعار",
                      "Only the business owner can change the logo")


def process_logo(raw: bytes) -> tuple[bytes, int, int]:
    """Validate an uploaded image and return (webp_bytes, width, height). Raises AppError on bad input."""
    if len(raw) > MAX_UPLOAD_BYTES:
        raise TOO_LARGE
    if not raw:
        raise BAD_IMAGE
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(raw), formats=ALLOWED_FORMATS) as probe:
                w, h = probe.size
                if w > MAX_SOURCE_SIDE or h > MAX_SOURCE_SIDE or w * h > MAX_SOURCE_PIXELS:
                    raise TOO_MANY_PIXELS
                probe.verify()   # structural check; the image must be reopened afterwards
            with Image.open(io.BytesIO(raw), formats=ALLOWED_FORMATS) as im:
                im.seek(0)       # animated input: first frame only
                im = ImageOps.exif_transpose(im)
                im = im.convert("RGBA")
    except AppError:
        raise
    except (UnidentifiedImageError, Image.DecompressionBombError, Image.DecompressionBombWarning,
            OSError, SyntaxError, ValueError, EOFError):
        raise BAD_IMAGE from None
    im.thumbnail((OUTPUT_SIDE, OUTPUT_SIDE), Image.Resampling.LANCZOS)
    for quality in (90, 80, 65, 50):
        buf = io.BytesIO()
        im.save(buf, "WEBP", quality=quality, method=6)   # no exif/icc/xmp arguments: nothing carried over
        out = buf.getvalue()
        if len(out) <= OUTPUT_MAX_BYTES:
            return out, im.width, im.height
    raise TOO_LARGE   # practically unreachable for 512 px


async def _member_role(db: AsyncSession, user: User, business_id: uuid.UUID) -> str:
    """Membership is checked first; only then is the tenant switched to this business (RLS)."""
    set_tenant(db, user_id=user.id)
    await db.commit()
    role = (await db.execute(select(BusinessMember.member_role).where(
        BusinessMember.user_id == user.id, BusinessMember.business_id == business_id))).scalar_one_or_none()
    if role is None:
        raise NOT_FOUND
    set_tenant(db, user_id=user.id, business_id=business_id)
    await db.commit()
    return role


async def save_logo(db: AsyncSession, business_id: uuid.UUID, raw: bytes) -> BusinessLogo:
    """Stores a logo for the business whose tenant context is already set."""
    content, w, h = process_logo(raw)
    sha = hashlib.sha256(content).hexdigest()
    row = await db.get(BusinessLogo, business_id)
    if row is None:
        row = BusinessLogo(business_id=business_id, content=content, mime="image/webp", width=w, height=h, sha256=sha)
        db.add(row)
    else:
        row.content, row.width, row.height, row.sha256 = content, w, h, sha
    await db.flush()
    return row


async def upload(db: AsyncSession, user: User, business_id: uuid.UUID, raw: bytes, request: Request) -> dict:
    if await _member_role(db, user, business_id) != "owner":
        raise OWNER_ONLY
    row = await save_logo(db, business_id, raw)
    await audit(db, "business.logo_updated", request=request, actor_user_id=user.id, business_id=business_id,
                target_type="business", target_id=str(business_id),
                meta={"bytes_in": len(raw), "bytes_out": len(row.content), "width": row.width, "height": row.height})
    await db.commit()
    return {"logo_version": row.sha256[:16], "width": row.width, "height": row.height}


async def remove(db: AsyncSession, user: User, business_id: uuid.UUID, request: Request) -> None:
    if await _member_role(db, user, business_id) != "owner":
        raise OWNER_ONLY
    res = await db.execute(delete(BusinessLogo).where(BusinessLogo.business_id == business_id))
    if res.rowcount:
        await audit(db, "business.logo_removed", request=request, actor_user_id=user.id, business_id=business_id,
                    target_type="business", target_id=str(business_id))
    await db.commit()


async def fetch(db: AsyncSession, user: User, business_id: uuid.UUID) -> BusinessLogo:
    await _member_role(db, user, business_id)
    row = await db.get(BusinessLogo, business_id)
    if row is None:
        raise NO_LOGO
    return row


async def logo_version(db: AsyncSession, business_id: uuid.UUID) -> str | None:
    """Short content hash used as a cache-busting query string; None when there is no logo."""
    sha = (await db.execute(select(BusinessLogo.sha256).where(BusinessLogo.business_id == business_id))).scalar()
    return sha[:16] if sha else None
