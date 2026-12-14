"""job_runs: add the 'partial' status (some businesses failed, others succeeded)

Revision ID: 0005
Revises: 0004
"""
from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_constraint(op.f("ck_job_runs_status"), "job_runs", type_="check")
    op.create_check_constraint(op.f("ck_job_runs_status"), "job_runs",
                               "status IN ('running', 'ok', 'partial', 'error', 'skipped')")


def downgrade() -> None:
    op.execute("UPDATE job_runs SET status = 'ok' WHERE status = 'partial'")
    op.drop_constraint(op.f("ck_job_runs_status"), "job_runs", type_="check")
    op.create_check_constraint(op.f("ck_job_runs_status"), "job_runs", "status IN ('running', 'ok', 'error', 'skipped')")
