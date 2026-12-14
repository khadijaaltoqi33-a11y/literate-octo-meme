"""Advanced financial intelligence persistence (Phase 4).

* recommendations / notifications / monitor_settings carry `business_id` and are protected by RLS (migration
  0004). Notifications are additionally private to their recipient (user_id) for reads and updates.
* A recommendation stores the evidence (numbers computed by code from the ledger), the suggested action (an
  allow-listed in-app link only: nothing is ever executed automatically), the estimated impact when it can be
  supported, and a confidence level with its reason. Texts are rendered from templates at creation.
* job_runs is a global operational log of scheduled jobs: counts and timings only, no business data.
"""

import uuid
from datetime import datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    SmallInteger,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, Timestamps, UUIDPk, in_check, utcnow

REC_KINDS = ("risk", "opportunity", "anomaly", "summary", "report", "info")
REC_SEVERITIES = ("info", "warning", "serious", "critical")
REC_STATUSES = ("new", "seen", "done", "dismissed", "resolved")
REC_CONFIDENCE = ("high", "medium", "low")
FEEDBACK = ("useful", "not_useful")
FEEDBACK_REASONS = ("wrong_data", "not_relevant", "already_known", "unclear", "other")
JOB_STATUSES = ("running", "ok", "partial", "error", "skipped")


def _bid() -> Mapped[uuid.UUID]:
    return mapped_column(UUID(as_uuid=True), ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False)


class Recommendation(UUIDPk, Timestamps, Base):
    __tablename__ = "recommendations"
    business_id: Mapped[uuid.UUID] = _bid()
    code: Mapped[str] = mapped_column(String(40))
    kind: Mapped[str] = mapped_column(String(12))
    severity: Mapped[str] = mapped_column(String(10))
    subject_key: Mapped[str] = mapped_column(String(80), default="", server_default="")
    period_key: Mapped[str] = mapped_column(String(20))
    text: Mapped[dict] = mapped_column(JSONB)              # {"ar": {...}, "en": {...}} rendered from templates
    evidence: Mapped[dict] = mapped_column(JSONB)          # supporting figures (baisa / pct strings)
    impact: Mapped[dict | None] = mapped_column(JSONB)     # {"amount_baisa", "basis"} when supportable
    confidence: Mapped[str] = mapped_column(String(6))
    confidence_reason: Mapped[str] = mapped_column(String(40))
    action: Mapped[dict | None] = mapped_column(JSONB)     # {"code", "link"} — a link, never an executed action
    status: Mapped[str] = mapped_column(String(10), default="new", server_default="new")
    status_changed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status_changed_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    feedback: Mapped[str | None] = mapped_column(String(12))
    feedback_reason: Mapped[str | None] = mapped_column(String(16))
    feedback_note: Mapped[str | None] = mapped_column(String(300))
    feedback_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    source: Mapped[str] = mapped_column(String(10), default="scheduled", server_default="scheduled")
    __table_args__ = (
        UniqueConstraint("business_id", "code", "subject_key", "period_key", name="uq_recommendations_dedupe"),
        CheckConstraint(in_check("kind", REC_KINDS), name="kind"),
        CheckConstraint(in_check("severity", REC_SEVERITIES), name="severity"),
        CheckConstraint(in_check("status", REC_STATUSES), name="status"),
        CheckConstraint(in_check("confidence", REC_CONFIDENCE), name="confidence"),
        CheckConstraint(f"feedback IS NULL OR {in_check('feedback', FEEDBACK)}", name="feedback"),
        CheckConstraint(f"feedback_reason IS NULL OR {in_check('feedback_reason', FEEDBACK_REASONS)}",
                        name="feedback_reason"),
        CheckConstraint("source IN ('scheduled', 'manual')", name="source"),
        Index("ix_recommendations_business_status", "business_id", "status", "created_at"),
    )


class Notification(UUIDPk, Base):
    __tablename__ = "notifications"
    business_id: Mapped[uuid.UUID] = _bid()
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"))
    recommendation_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("recommendations.id", ondelete="CASCADE"))
    type: Mapped[str] = mapped_column(String(12))          # recommendation kind
    severity: Mapped[str] = mapped_column(String(10))
    title: Mapped[dict] = mapped_column(JSONB)             # {"ar", "en"}
    link: Mapped[str] = mapped_column(String(200))
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Python-side default: the system job inserts for other users; with a server default SQLAlchemy would use
    # INSERT ... RETURNING, which Postgres checks against the recipient-only SELECT policy.
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, server_default=func.now())
    __table_args__ = (
        CheckConstraint(in_check("severity", REC_SEVERITIES), name="severity"),
        UniqueConstraint("user_id", "recommendation_id", name="uq_notifications_once"),
        Index("ix_notifications_user_business", "user_id", "business_id", "created_at"),
    )


class MonitorSettings(Timestamps, Base):
    """Per-business alert thresholds. Defaults are documented heuristics; the owner can change them."""
    __tablename__ = "monitor_settings"
    business_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("businesses.id", ondelete="CASCADE"), primary_key=True)
    low_cash_baisa: Mapped[int] = mapped_column(BigInteger, default=0, server_default="0")   # 0 = off
    expense_increase_pct: Mapped[int] = mapped_column(SmallInteger, default=25, server_default="25")
    receivable_days: Mapped[int] = mapped_column(SmallInteger, default=30, server_default="30")
    weekly_summary: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")
    monthly_report: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")
    notify_min_severity: Mapped[str] = mapped_column(String(10), default="warning", server_default="warning")
    last_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    __table_args__ = (
        CheckConstraint("low_cash_baisa >= 0", name="low_cash"),
        CheckConstraint("expense_increase_pct BETWEEN 5 AND 500", name="expense_pct"),
        CheckConstraint("receivable_days BETWEEN 7 AND 365", name="receivable_days"),
        CheckConstraint(in_check("notify_min_severity", REC_SEVERITIES), name="notify_min"),
    )


class JobRun(UUIDPk, Base):
    __tablename__ = "job_runs"
    job_name: Mapped[str] = mapped_column(String(40))
    run_key: Mapped[str] = mapped_column(String(20))       # e.g. 2026-12-13 / 2026-W50 / 2026-12
    status: Mapped[str] = mapped_column(String(10), default="running")
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    stats: Mapped[dict] = mapped_column(JSONB, default=dict, server_default="{}")
    error: Mapped[str | None] = mapped_column(String(300))
    businesses: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    __table_args__ = (
        UniqueConstraint("job_name", "run_key", name="uq_job_runs_once"),
        CheckConstraint(in_check("status", JOB_STATUSES), name="status"),
    )
