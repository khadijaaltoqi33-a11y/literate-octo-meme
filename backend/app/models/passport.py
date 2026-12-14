"""Digital financial passport and consent-based sharing (Phase 5).

* passports: an owner-generated, signed snapshot of figures computed by code from the business's own records.
  The data is self-reported and NOT audited; every rendering says so.
* share_grants: one explicit, recorded, revocable consent to share selected sections with one financing
  organization until `expires_at`. The grant stores its own filtered copy of the snapshot (and the PDF), so the
  receiving organization never reads the ledger. RLS (migration 0006) hides revoked or expired grants from the
  organization at the database level.
* share_access_log: every view/download/denied attempt, visible to the owner and the organization.
* info_requests: a financing organization asks for more information; the owner answers (or shares again).
"""

import uuid
from datetime import date, datetime

from sqlalchemy import CheckConstraint, Date, DateTime, ForeignKey, Index, Integer, LargeBinary, String, Text, func
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, UUIDPk, in_check

PASSPORT_SECTIONS = ("profile", "revenue", "expenses", "profit", "cash_flow", "indicators", "completeness", "health")
ACCESS_ACTIONS = ("link_opened", "viewed", "pdf_downloaded", "info_requested", "denied_revoked", "denied_expired",
                  "denied_wrong_org")
INFO_ITEMS = ("more_history", "bank_statements", "explain_changes", "receivables_detail", "business_plan", "other")
INFO_STATUSES = ("open", "answered", "declined", "closed")


def _bid() -> Mapped[uuid.UUID]:
    return mapped_column(UUID(as_uuid=True), ForeignKey("businesses.id", ondelete="CASCADE"), index=True)


class Passport(UUIDPk, Base):
    __tablename__ = "passports"
    __table_args__ = (CheckConstraint("period_from <= period_to", name="period"),)
    business_id: Mapped[uuid.UUID] = _bid()
    version: Mapped[int] = mapped_column(Integer)
    period_from: Mapped[date] = mapped_column(Date)
    period_to: Mapped[date] = mapped_column(Date)
    months: Mapped[int] = mapped_column(Integer)
    snapshot: Mapped[dict] = mapped_column(JSONB)
    snapshot_sha256: Mapped[str] = mapped_column(String(64))
    signature: Mapped[str] = mapped_column(String(64))     # HMAC-SHA256 of the canonical snapshot
    generated_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    generated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class ShareGrant(UUIDPk, Base):
    __tablename__ = "share_grants"
    __table_args__ = (
        CheckConstraint("expires_at > created_at", name="expiry"),
        CheckConstraint("cardinality(sections) >= 1", name="sections"),
        Index("ix_share_grants_org", "organization_id", "expires_at"),
    )
    business_id: Mapped[uuid.UUID] = _bid()
    passport_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("passports.id", ondelete="CASCADE"))
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"))
    sections: Mapped[list[str]] = mapped_column(ARRAY(String(20)))
    purpose: Mapped[str] = mapped_column(String(200), default="")
    snapshot: Mapped[dict] = mapped_column(JSONB)          # the shared subset only
    snapshot_sha256: Mapped[str] = mapped_column(String(64))
    signature: Mapped[str] = mapped_column(String(64))
    pdf: Mapped[bytes] = mapped_column(LargeBinary)
    pdf_sha256: Mapped[str] = mapped_column(String(64), index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    consent_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("consent_records.id"))
    created_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))


class ShareAccess(UUIDPk, Base):
    __tablename__ = "share_access_log"
    __table_args__ = (CheckConstraint(in_check("action", ACCESS_ACTIONS), name="action"),
                      Index("ix_share_access_grant_time", "grant_id", "occurred_at"))
    grant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("share_grants.id", ondelete="CASCADE"))
    business_id: Mapped[uuid.UUID] = _bid()
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"))
    actor_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    action: Mapped[str] = mapped_column(String(20))
    ip_hash: Mapped[str | None] = mapped_column(String(64))
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class InfoRequest(UUIDPk, Base):
    __tablename__ = "info_requests"
    __table_args__ = (CheckConstraint(in_check("status", INFO_STATUSES), name="status"),
                      CheckConstraint("cardinality(items) >= 1", name="items"))
    grant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("share_grants.id", ondelete="CASCADE"))
    business_id: Mapped[uuid.UUID] = _bid()
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"))
    requested_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    items: Mapped[list[str]] = mapped_column(ARRAY(String(20)))
    message: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(10), default="open")
    response: Mapped[str | None] = mapped_column(Text)
    responded_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    responded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
