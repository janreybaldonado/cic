"""Add skill analytics and academic-term capacity plans."""

from alembic import op
import sqlalchemy as sa

revision = "20261202_operational"
down_revision = "20261202_initial"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("programs", sa.Column("skill_tags", sa.Text(), nullable=False, server_default=""))
    op.add_column("graduates", sa.Column("skill_tags", sa.Text(), nullable=False, server_default=""))
    op.add_column("labor_signals", sa.Column("skill_tags", sa.Text(), nullable=False, server_default=""))
    op.create_table(
        "capacity_plans",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("program_id", sa.String(), sa.ForeignKey("programs.id"), nullable=False),
        sa.Column("academic_year", sa.String(), nullable=False),
        sa.Column("term", sa.String(), nullable=False),
        sa.Column("proposed_capacity", sa.Integer(), nullable=False),
        sa.Column("approved_capacity", sa.Integer(), nullable=True),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("rationale", sa.Text(), nullable=False),
        sa.Column("created_by", sa.String(), nullable=False),
        sa.UniqueConstraint("program_id", "academic_year", "term", name="uq_capacity_plan_period"),
    )


def downgrade():
    op.drop_table("capacity_plans")
    op.drop_column("labor_signals", "skill_tags")
    op.drop_column("graduates", "skill_tags")
    op.drop_column("programs", "skill_tags")
