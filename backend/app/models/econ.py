"""Regional economic analytics (Phase 5).

The economic development portal never reads these tables directly: the runtime role has NO privileges on them.
It calls SECURITY DEFINER functions (migration 0006) that return aggregates only, and only for groups of at least
k distinct businesses (k >= 5, enforced inside the database).

* econ_panel_businesses / econ_panel_monthly: a SYNTHETIC demonstration panel (generated, clearly labelled; no
  real business). `ref` is a meaningless sequence number.
* The live source is the materialized view `econ_live_monthly`, built from the ledgers of businesses that gave
  aggregate-analytics consent (business_profiles.aggregate_consent).
"""

from datetime import date, datetime

from sqlalchemy import BigInteger, CheckConstraint, Date, DateTime, ForeignKey, Integer, String, func
from sqlalchemy.dialects.postgresql import ARRAY, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, in_check
from app.models.enums import BUSINESS_CATEGORIES, REGION_WILAYATS

CHALLENGES = ("late_payments", "rising_costs", "cash_shortage", "low_demand", "supplier_delays", "pricing_pressure",
              "record_keeping", "competition")


class EconPanelBusiness(Base):
    __tablename__ = "econ_panel_businesses"
    __table_args__ = (CheckConstraint(in_check("wilayat", REGION_WILAYATS), name="wilayat"),
                      CheckConstraint(in_check("sector", BUSINESS_CATEGORIES), name="sector"))
    ref: Mapped[int] = mapped_column(Integer, primary_key=True)
    wilayat: Mapped[str] = mapped_column(String(30))
    sector: Mapped[str] = mapped_column(String(30))
    challenges: Mapped[list[str]] = mapped_column(ARRAY(String(20)), default=list)
    financing_need_baisa: Mapped[int] = mapped_column(BigInteger, default=0)


class EconPanelMonth(Base):
    __tablename__ = "econ_panel_monthly"
    ref: Mapped[int] = mapped_column(Integer, ForeignKey("econ_panel_businesses.ref", ondelete="CASCADE"),
                                     primary_key=True)
    month: Mapped[date] = mapped_column(Date, primary_key=True)
    revenue_baisa: Mapped[int] = mapped_column(BigInteger)
    expenses_baisa: Mapped[int] = mapped_column(BigInteger)
    transactions: Mapped[int] = mapped_column(Integer)


class FeedbackReview(Base):
    """An administrator's review mark on a user's feedback about a recommendation (no business data)."""
    __tablename__ = "feedback_reviews"
    recommendation_id: Mapped[str] = mapped_column(
        UUID(as_uuid=True), ForeignKey("recommendations.id", ondelete="CASCADE"), primary_key=True)
    reviewed_by: Mapped[str | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    reviewed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    note: Mapped[str] = mapped_column(String(300), default="", server_default="")
