"""Track proposal implementation deliverables and evidence."""

from alembic import op
import sqlalchemy as sa


revision = "20261203_deliverables"
down_revision = "20261202_user_emails"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "project_deliverables",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("category", sa.String(length=100), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("owner_role", sa.String(length=100), nullable=False),
        sa.Column("target_date", sa.Date(), nullable=True),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("evidence_reference", sa.Text(), nullable=False),
        sa.Column("notes", sa.Text(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_by", sa.String(length=254), nullable=False),
    )


def downgrade():
    op.drop_table("project_deliverables")
