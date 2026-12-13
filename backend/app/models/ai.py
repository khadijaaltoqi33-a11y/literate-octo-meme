"""AI assistant persistence (Phase 3).

* Every row carries `business_id` and is protected by RLS (migration 0003), exactly like the ledger tables.
* `ai_messages` stores only the user's text and the assistant's final reply plus structured cards. Private
  model reasoning is never requested and never stored.
* `ai_pending_actions` holds a *validated proposal* (a TxnIn payload produced by code, not by the model). It
  becomes a real transaction only through POST /ai/actions/{id}/confirm, i.e. an explicit button press.
"""

import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, ForeignKeyConstraint, Index, Integer, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, Timestamps, UUIDPk, in_check

AI_ROLES = ("user", "assistant")
AI_MODES = ("llm", "rules")
AI_CHANNELS = ("text", "voice")
TOOL_STATUSES = ("ok", "rejected", "error", "denied")
ACTION_STATUSES = ("pending", "confirmed", "cancelled", "expired")


def _bid() -> Mapped[uuid.UUID]:
    return mapped_column(UUID(as_uuid=True), ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False)


class AIConversation(UUIDPk, Timestamps, Base):
    __tablename__ = "ai_conversations"
    business_id: Mapped[uuid.UUID] = _bid()
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"))
    title: Mapped[str] = mapped_column(String(120), default="")
    # clarification state: the draft being completed across turns (validated data only)
    context: Mapped[dict] = mapped_column(JSONB, default=dict, server_default="{}")
    __table_args__ = (Index("ix_ai_conversations_business_user", "business_id", "user_id", "updated_at"),)


class AIMessage(UUIDPk, Base):
    __tablename__ = "ai_messages"
    business_id: Mapped[uuid.UUID] = _bid()
    conversation_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("ai_conversations.id", ondelete="CASCADE")
    )
    role: Mapped[str] = mapped_column(String(10))
    channel: Mapped[str] = mapped_column(String(10), default="text")
    content: Mapped[str] = mapped_column(Text)
    cards: Mapped[list] = mapped_column(JSONB, default=list, server_default="[]")
    intent: Mapped[str | None] = mapped_column(String(40))
    mode: Mapped[str | None] = mapped_column(String(10))  # llm | rules (assistant messages)
    provider: Mapped[str | None] = mapped_column(String(20))
    model: Mapped[str | None] = mapped_column(String(80))
    latency_ms: Mapped[int | None] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    __table_args__ = (
        CheckConstraint(in_check("role", AI_ROLES), name="role"),
        CheckConstraint(in_check("channel", AI_CHANNELS), name="channel"),
        CheckConstraint(f"mode IS NULL OR {in_check('mode', AI_MODES)}", name="mode"),
        Index("ix_ai_messages_conversation", "conversation_id", "created_at"),
    )


class AIToolExecution(UUIDPk, Base):
    __tablename__ = "ai_tool_executions"
    business_id: Mapped[uuid.UUID] = _bid()
    message_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("ai_messages.id", ondelete="CASCADE")
    )
    tool_name: Mapped[str] = mapped_column(String(60))
    args: Mapped[dict] = mapped_column(JSONB, default=dict)
    result_summary: Mapped[dict] = mapped_column(JSONB, default=dict)
    status: Mapped[str] = mapped_column(String(10))
    duration_ms: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    __table_args__ = (
        CheckConstraint(in_check("status", TOOL_STATUSES), name="status"),
        Index("ix_ai_tool_executions_message", "message_id"),
    )


class AIPendingAction(UUIDPk, Timestamps, Base):
    __tablename__ = "ai_pending_actions"
    business_id: Mapped[uuid.UUID] = _bid()
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"))
    conversation_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("ai_conversations.id", ondelete="CASCADE")
    )
    message_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("ai_messages.id", ondelete="SET NULL")
    )
    action_type: Mapped[str] = mapped_column(String(30), default="create_transaction")
    channel: Mapped[str] = mapped_column(String(10), default="text")
    payload: Mapped[dict] = mapped_column(JSONB)  # TxnIn (without idempotency key), validated by code
    preview: Mapped[dict] = mapped_column(JSONB)  # what the user sees on the card (computed by code)
    payload_hash: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(12), default="pending")
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    transaction_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    edited: Mapped[bool] = mapped_column(default=False)
    note: Mapped[str] = mapped_column(Text, default="")
    __table_args__ = (
        CheckConstraint(in_check("status", ACTION_STATUSES), name="status"),
        CheckConstraint(in_check("channel", AI_CHANNELS), name="channel"),
        ForeignKeyConstraint(
            ["business_id", "transaction_id"],
            ["transactions.business_id", "transactions.id"],
            name="fk_ai_pending_actions_txn",
        ),
        Index("ix_ai_pending_actions_business_status", "business_id", "status"),
    )
