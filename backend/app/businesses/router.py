import uuid

from fastapi import APIRouter, Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.deps import require_roles
from app.businesses import service
from app.businesses.schemas import BusinessOut, OnboardingIn
from app.core.db import get_db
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
