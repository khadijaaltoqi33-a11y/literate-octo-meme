"""business logos: one re-encoded image per business (tenant-isolated with RLS)

Revision ID: 0008
Revises: 0007
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "business_logos",
        sa.Column("business_id", UUID(as_uuid=True), sa.ForeignKey("businesses.id", ondelete="CASCADE"),
                  primary_key=True),
        sa.Column("content", sa.LargeBinary(), nullable=False),
        sa.Column("mime", sa.String(20), nullable=False),
        sa.Column("width", sa.SmallInteger(), nullable=False),
        sa.Column("height", sa.SmallInteger(), nullable=False),
        sa.Column("sha256", sa.String(64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("mime IN ('image/webp')", name="ck_business_logos_mime"),
        sa.CheckConstraint("octet_length(content) <= 524288", name="ck_business_logos_size"),
        sa.CheckConstraint("width BETWEEN 1 AND 512 AND height BETWEEN 1 AND 512", name="ck_business_logos_dims"),
    )
    op.execute("ALTER TABLE business_logos ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE business_logos FORCE ROW LEVEL SECURITY")
    cond = "business_id = app_business_id()"
    op.execute(f"CREATE POLICY business_logos_tenant ON business_logos FOR ALL USING ({cond}) WITH CHECK ({cond})")
    op.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON business_logos TO dafter_app")


def downgrade() -> None:
    op.execute("REVOKE ALL ON business_logos FROM dafter_app")
    op.execute("DROP POLICY IF EXISTS business_logos_tenant ON business_logos")
    op.drop_table("business_logos")
