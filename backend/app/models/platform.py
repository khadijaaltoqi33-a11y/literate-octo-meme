"""Platform configuration (Phase 5): plans, subscriptions (demonstration mode: no payments), feature flags and
application settings. Plans/flags/settings are global; subscriptions belong to a business or an organization and
are protected by RLS (migration 0006)."""

import uuid
from datetime import datetime

from sqlalchemy import BigInteger, Boolean, CheckConstraint, DateTime, ForeignKey, Index, Integer, String, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, Timestamps, UUIDPk, in_check

PLAN_TIERS = ("free", "professional", "institutional")
PLAN_AUDIENCES = ("business", "organization")
BILLING_CYCLES = ("monthly", "annual")
SUB_STATUSES = ("trial", "active", "cancelled", "expired")


class Plan(Timestamps, Base):
    __tablename__ = "plans"
    __table_args__ = (
        CheckConstraint(in_check("tier", PLAN_TIERS), name="tier"),
        CheckConstraint(in_check("audience", PLAN_AUDIENCES), name="audience"),
        CheckConstraint("monthly_price_baisa >= 0 AND annual_price_baisa >= 0", name="prices"),
    )
    code: Mapped[str] = mapped_column(String(20), primary_key=True)
    tier: Mapped[str] = mapped_column(String(20))
    audience: Mapped[str] = mapped_column(String(20))
    name_ar: Mapped[str] = mapped_column(String(60))
    name_en: Mapped[str] = mapped_column(String(60))
    monthly_price_baisa: Mapped[int] = mapped_column(BigInteger, default=0)
    annual_price_baisa: Mapped[int] = mapped_column(BigInteger, default=0)
    features: Mapped[list] = mapped_column(JSONB, default=list)
    prices_illustrative: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")
    sort: Mapped[int] = mapped_column(Integer, default=0, server_default="0")


class Subscription(UUIDPk, Timestamps, Base):
    __tablename__ = "subscriptions"
    __table_args__ = (
        CheckConstraint("(business_id IS NULL) <> (organization_id IS NULL)", name="one_owner"),
        CheckConstraint(in_check("cycle", BILLING_CYCLES), name="cycle"),
        CheckConstraint(in_check("status", SUB_STATUSES), name="status"),
        CheckConstraint("seats >= 1", name="seats"),
        Index("uq_subscriptions_business", "business_id", unique=True, postgresql_where="business_id IS NOT NULL"),
        Index("uq_subscriptions_org", "organization_id", unique=True, postgresql_where="organization_id IS NOT NULL"),
    )
    business_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("businesses.id", ondelete="CASCADE"))
    organization_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"))
    plan_code: Mapped[str] = mapped_column(String(20), ForeignKey("plans.code"))
    cycle: Mapped[str] = mapped_column(String(10), default="monthly")
    status: Mapped[str] = mapped_column(String(10), default="active")
    price_baisa: Mapped[int] = mapped_column(BigInteger, default=0)   # price shown when chosen (illustrative)
    seats: Mapped[int] = mapped_column(Integer, default=1, server_default="1")
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    current_period_end: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    trial_ends_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    demo_mode: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")   # never charged
    license_features: Mapped[list] = mapped_column(JSONB, default=list, server_default="[]")  # institutional
    updated_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))


class FeatureFlag(Base):
    __tablename__ = "feature_flags"
    key: Mapped[str] = mapped_column(String(40), primary_key=True)
    enabled: Mapped[bool] = mapped_column(Boolean)
    description_ar: Mapped[str] = mapped_column(String(200))
    description_en: Mapped[str] = mapped_column(String(200))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))


class AppSetting(Base):
    __tablename__ = "app_settings"
    key: Mapped[str] = mapped_column(String(40), primary_key=True)
    value: Mapped[dict] = mapped_column(JSONB)   # {"v": <value>}
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
