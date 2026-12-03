"""Add email sign-in identifiers to user accounts."""

import re

from alembic import op
import sqlalchemy as sa

revision = "20261202_user_emails"
down_revision = "20261202_signal_provenance"
branch_labels = None
depends_on = None


DEMO_EMAILS = {
    "admin": "nir.admin@example.test",
    "chmsu": "chmsu.registrar@example.test",
    "analyst": "labor.analyst@example.test",
}


def upgrade():
    op.add_column("users", sa.Column("email", sa.String(length=254), nullable=True))
    connection = op.get_bind()
    rows = connection.execute(sa.text("SELECT id, username FROM users")).mappings().all()
    for row in rows:
        username = row["username"]
        email = DEMO_EMAILS.get(username.casefold())
        if email is None:
            local_part = re.sub(r"[^a-z0-9._+-]", ".", username.casefold()).strip(".") or "user"
            suffix = re.sub(r"[^a-z0-9]", "", row["id"].casefold())[-12:] or "account"
            email = f"{local_part[:60]}+{suffix}@example.invalid"
        connection.execute(
            sa.text("UPDATE users SET email = :email WHERE id = :id"),
            {"email": email, "id": row["id"]},
        )
    with op.batch_alter_table("users") as batch_op:
        batch_op.alter_column("email", existing_type=sa.String(length=254), nullable=False)
        batch_op.create_unique_constraint("uq_users_email", ["email"])


def downgrade():
    with op.batch_alter_table("users") as batch_op:
        batch_op.drop_constraint("uq_users_email", type_="unique")
        batch_op.drop_column("email")
