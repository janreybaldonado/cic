"""Record follow-up actions for student retention alerts."""

from alembic import op
import sqlalchemy as sa


revision = "20261204_interventions"
down_revision = "20261203_deliverables"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "interventions",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("student_id", sa.String(), sa.ForeignKey("students.id"), nullable=False),
        sa.Column("alert_id", sa.String(), sa.ForeignKey("alerts.id"), nullable=True),
        sa.Column("intervention_type", sa.String(length=100), nullable=False),
        sa.Column("notes", sa.Text(), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("follow_up_date", sa.Date(), nullable=True),
        sa.Column("created_by", sa.String(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_interventions_student_id", "interventions", ["student_id"])
    op.create_index("ix_interventions_alert_id", "interventions", ["alert_id"])


def downgrade():
    op.drop_index("ix_interventions_alert_id", table_name="interventions")
    op.drop_index("ix_interventions_student_id", table_name="interventions")
    op.drop_table("interventions")
