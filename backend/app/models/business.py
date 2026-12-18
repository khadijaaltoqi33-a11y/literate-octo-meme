import uuid
from datetime import datetime

from sqlalchemy import Boolean, CheckConstraint, DateTime, ForeignKey, LargeBinary, SmallInteger, String, Text
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, Timestamps, UUIDPk, in_check
from app.models.enums import BUSINESS_CATEGORIES, MEMBER_ROLES, PAYMENT_METHODS, RECORDING_METHODS, WILAYATS


class Business(UUIDPk, Timestamps, Base):
    __tablename__ = "businesses"
    __table_args__ = (
        CheckConstraint(in_check("category", BUSINESS_CATEGORIES), name="category"),
        CheckConstraint(in_check("wilayat", WILAYATS), name="wilayat"),
        CheckConstraint("currency = 'OMR'", name="currency"),
        CheckConstraint("status IN ('active','suspended','archived')", name="status"),
    )
    name: Mapped[str] = mapped_column(String(120))
    category: Mapped[str] = mapped_column(String(30))
    wilayat: Mapped[str] = mapped_column(String(30))
    governorate: Mapped[str] = mapped_column(String(40), default="north_al_sharqiyah",
                                             server_default="north_al_sharqiyah")
    currency: Mapped[str] = mapped_column(String(3), default="OMR", server_default="OMR")
    status: Mapped[str] = mapped_column(String(20), default="active", server_default="active")
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    onboarding_completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class BusinessProfile(Timestamps, Base):
    __tablename__ = "business_profiles"
    __table_args__ = (
        CheckConstraint(in_check("recording_method", RECORDING_METHODS), name="recording_method"),
        CheckConstraint(
            "payment_methods <@ ARRAY[" + ",".join(f"'{p}'" for p in PAYMENT_METHODS) + "]::varchar[]"
            " AND cardinality(payment_methods) >= 1", name="payment_methods"),
        CheckConstraint("jsonb_typeof(fixed_expenses) = 'array'", name="fixed_expenses_array"),
    )
    business_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("businesses.id", ondelete="CASCADE"), primary_key=True)
    products_description: Mapped[str] = mapped_column(Text, default="")
    recording_method: Mapped[str] = mapped_column(String(30))
    has_fixed_expenses: Mapped[bool] = mapped_column(Boolean, default=False)
    # [{"label": str, "monthly_baisa": int}] — integer baisa, never floats
    fixed_expenses: Mapped[list] = mapped_column(JSONB, default=list, server_default="[]")
    payment_methods: Mapped[list[str]] = mapped_column(ARRAY(String(20)))
    aggregate_consent: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")


class BusinessMember(Base):
    __tablename__ = "business_members"
    __table_args__ = (CheckConstraint(in_check("member_role", MEMBER_ROLES), name="member_role"),)
    business_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("businesses.id", ondelete="CASCADE"), primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), primary_key=True, index=True)
    member_role: Mapped[str] = mapped_column(String(10), default="owner")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class BusinessLogo(Timestamps, Base):
    """The business's logo, stored after validation and re-encoding to WebP (metadata stripped)."""
    __tablename__ = "business_logos"
    __table_args__ = (
        CheckConstraint("mime IN ('image/webp')", name="mime"),
        CheckConstraint("octet_length(content) <= 524288", name="size"),
        CheckConstraint("width BETWEEN 1 AND 512 AND height BETWEEN 1 AND 512", name="dims"),
    )
    business_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("businesses.id", ondelete="CASCADE"), primary_key=True)
    content: Mapped[bytes] = mapped_column(LargeBinary)
    mime: Mapped[str] = mapped_column(String(20))
    width: Mapped[int] = mapped_column(SmallInteger)
    height: Mapped[int] = mapped_column(SmallInteger)
    sha256: Mapped[str] = mapped_column(String(64))
