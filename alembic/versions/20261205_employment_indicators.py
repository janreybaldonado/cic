"""Store regional employment context separately from vacancy demand."""

from alembic import op
import sqlalchemy as sa


revision = "20261205_employment_indicators"
down_revision = "20261204_interventions"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "employment_indicators",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("geography", sa.String(length=120), nullable=False),
        sa.Column("occupation_group", sa.String(length=160), nullable=False),
        sa.Column("year", sa.Integer(), nullable=False),
        sa.Column("employed_persons", sa.Float(), nullable=False),
        sa.Column("source", sa.String(length=200), nullable=False),
        sa.Column("source_url", sa.String(length=1000), nullable=False),
        sa.Column("unit", sa.String(length=40), nullable=False, server_default="persons"),
        sa.UniqueConstraint("source", "geography", "occupation_group", "year", name="uq_employment_indicator_observation"),
    )


def downgrade():
    op.drop_table("employment_indicators")
