import uuid

from fastapi import APIRouter, Depends, File, Request, Response, UploadFile
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.deps import require_roles
from app.businesses import logo, service
from app.businesses.schemas import BusinessOut, OnboardingIn
from app.core.db import get_db
from app.core.ratelimit import limiter
from app.models import User

router = APIRouter(prefix="/api/v1/businesses", tags=["businesses"])
owner_only = require_roles("owner")


@router.post("", response_model=BusinessOut, status_code=201)
async def onboard(data: OnboardingIn, request: Request, user: User = Depends(owner_only),
                  db: AsyncSession = Depends(get_db)):
    """Conversational onboarding result: creates the business, its profile and the owner membership."""
    bid = await service.create_business(db, user, data, request)
    return await service.get_business(db, user, bid)


@router.get("", response_model=list[BusinessOut])
async def list_mine(user: User = Depends(owner_only), db: AsyncSession = Depends(get_db)):
    return await service.list_businesses(db, user)


@router.get("/{business_id}", response_model=BusinessOut)
async def get_one(business_id: uuid.UUID, user: User = Depends(owner_only), db: AsyncSession = Depends(get_db)):
    return await service.get_business(db, user, business_id)


@router.get("/{business_id}/logo", responses={200: {"content": {"image/webp": {}}}})
async def get_logo(business_id: uuid.UUID, request: Request, user: User = Depends(owner_only),
                   db: AsyncSession = Depends(get_db)):
    """Any member of the business can read its logo. Always a re-encoded WebP produced by the server."""
    row = await logo.fetch(db, user, business_id)
    etag = f'"{row.sha256[:32]}"'
    headers = {"etag": etag, "cache-control": "private, max-age=3600",
               "x-content-type-options": "nosniff"}   # the global middleware adds CSP default-src 'none'
    if request.headers.get("if-none-match") == etag:
        return Response(status_code=304, headers=headers)
    return Response(row.content, media_type="image/webp", headers=headers)


@router.put("/{business_id}/logo")
@limiter.limit("20/hour")
async def put_logo(business_id: uuid.UUID, request: Request, file: UploadFile = File(...),
                   user: User = Depends(owner_only), db: AsyncSession = Depends(get_db)) -> dict:
    """Owner only. PNG/JPEG/WebP up to 2 MB; stored re-encoded (metadata removed, max 512 px)."""
    raw = await file.read(logo.MAX_UPLOAD_BYTES + 1)
    return await logo.upload(db, user, business_id, raw, request)


@router.delete("/{business_id}/logo", status_code=204)
async def delete_logo(business_id: uuid.UUID, request: Request, user: User = Depends(owner_only),
                      db: AsyncSession = Depends(get_db)) -> Response:
    await logo.remove(db, user, business_id, request)
    return Response(status_code=204)
