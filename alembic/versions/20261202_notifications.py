"""Add consent-gated encrypted contact fields and notification delivery records."""

from alembic import op
import sqlalchemy as sa

revision = "20261202_notifications"
down_revision = "20261202_operational"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("students", sa.Column("contact_email_enc", sa.Text(), nullable=True))
    op.add_column("students", sa.Column("contact_phone_enc", sa.Text(), nullable=True))
    op.add_column("students", sa.Column("notification_consent", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.create_table(
        "notification_deliveries",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("alert_id", sa.String(), sa.ForeignKey("alerts.id"), nullable=False),
        sa.Column("student_id", sa.String(), sa.ForeignKey("students.id"), nullable=False),
        sa.Column("channel", sa.String(), nullable=False),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("result", sa.Text(), nullable=False),
        sa.Column("attempt_count", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("alert_id", "channel", name="uq_notification_alert_channel"),
    )


def downgrade():
    op.drop_table("notification_deliveries")
    op.drop_column("students", "notification_consent")
    op.drop_column("students", "contact_phone_enc")
    op.drop_column("students", "contact_email_enc")
