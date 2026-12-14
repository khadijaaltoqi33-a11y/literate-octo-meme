"""account rights: deletion request timestamp (7-day grace period before the purge)

Revision ID: 0007
Revises: 0006
"""
import sqlalchemy as sa
from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("users", sa.Column("deletion_requested_at", sa.DateTime(timezone=True), nullable=True))
    op.create_index("ix_users_pending_deletion", "users", ["deletion_requested_at"],
                    postgresql_where=sa.text("status = 'pending_deletion'"))


def downgrade() -> None:
    op.drop_index("ix_users_pending_deletion", table_name="users")
    op.drop_column("users", "deletion_requested_at")
