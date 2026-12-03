"""Initial NIR GSDS schema."""

from alembic import op
import sqlalchemy as sa

revision = "20261202_initial"
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("institutions", sa.Column("id", sa.String(), primary_key=True), sa.Column("name", sa.String(), nullable=False), sa.Column("province", sa.String(), nullable=False), sa.Column("short_name", sa.String(), nullable=False), sa.Column("campuses", sa.Text(), nullable=False))
    op.create_table("users", sa.Column("id", sa.String(), primary_key=True), sa.Column("username", sa.String(), nullable=False, unique=True), sa.Column("password_hash", sa.String(), nullable=False), sa.Column("name", sa.String(), nullable=False), sa.Column("role", sa.String(), nullable=False), sa.Column("institution_id", sa.String(), sa.ForeignKey("institutions.id")))
    op.create_table("programs", sa.Column("id", sa.String(), primary_key=True), sa.Column("institution_id", sa.String(), sa.ForeignKey("institutions.id"), nullable=False), sa.Column("name", sa.String(), nullable=False), sa.Column("category", sa.String(), nullable=False), sa.Column("graduates", sa.Integer(), nullable=False), sa.Column("employed", sa.Integer(), nullable=False), sa.Column("underemployed", sa.Integer(), nullable=False), sa.Column("enrollment", sa.Integer(), nullable=False), sa.Column("base_capacity", sa.Integer(), nullable=False), sa.Column("demand", sa.Integer(), nullable=False))
    op.create_table("students", sa.Column("id", sa.String(), primary_key=True), sa.Column("name", sa.String(), nullable=False), sa.Column("institution_id", sa.String(), sa.ForeignKey("institutions.id"), nullable=False), sa.Column("program_id", sa.String(), sa.ForeignKey("programs.id"), nullable=False), sa.Column("year_level", sa.Integer(), nullable=False), sa.Column("gpa", sa.Float(), nullable=False), sa.Column("attendance", sa.Float(), nullable=False), sa.Column("milestones", sa.Integer(), nullable=False), sa.Column("status", sa.String(), nullable=False))
    op.create_table("graduates", sa.Column("id", sa.String(), primary_key=True), sa.Column("name", sa.String(), nullable=False), sa.Column("institution_id", sa.String(), sa.ForeignKey("institutions.id"), nullable=False), sa.Column("program_id", sa.String(), sa.ForeignKey("programs.id"), nullable=False), sa.Column("graduation_year", sa.Integer(), nullable=False), sa.Column("employed", sa.Boolean(), nullable=False), sa.Column("matched", sa.Boolean(), nullable=False), sa.Column("occupation", sa.String(), nullable=False))
    op.create_table("labor_signals", sa.Column("id", sa.Integer(), primary_key=True), sa.Column("occupation", sa.String(), nullable=False), sa.Column("category", sa.String(), nullable=False), sa.Column("vacancies", sa.Integer(), nullable=False), sa.Column("monthly_growth", sa.Float(), nullable=False), sa.Column("province", sa.String(), nullable=False), sa.Column("source", sa.String(), nullable=False))
    op.create_table("alerts", sa.Column("id", sa.String(), primary_key=True), sa.Column("student_id", sa.String(), sa.ForeignKey("students.id"), nullable=False), sa.Column("severity", sa.String(), nullable=False), sa.Column("message", sa.Text(), nullable=False), sa.Column("resolved", sa.Boolean(), nullable=False))
    op.create_table("audit_logs", sa.Column("id", sa.Integer(), primary_key=True), sa.Column("actor", sa.String(), nullable=False), sa.Column("role", sa.String(), nullable=False), sa.Column("action", sa.String(), nullable=False), sa.Column("details", sa.Text(), nullable=False))
    op.create_table("system_settings", sa.Column("key", sa.String(), primary_key=True), sa.Column("value", sa.String(), nullable=False))


def downgrade():
    for table in ("system_settings", "audit_logs", "alerts", "labor_signals", "graduates", "students", "programs", "users", "institutions"):
        op.drop_table(table)
