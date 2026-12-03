"""Add source provenance to labor demand signals."""

from alembic import op
import sqlalchemy as sa

revision = "20261202_signal_provenance"
down_revision = "20261202_seed_skills"
branch_labels = None
depends_on = None


DEMO_SIGNALS = [
    ("Software Developer", "IT", 155, "Negros Occidental", "PESO Negros Occidental"),
    ("Registered Nurse", "Health", 138, "Negros Oriental", "DOLE Region VI/NIR"),
    ("Electrical Engineer", "Engineering", 74, "Negros Occidental", "Industry Registry"),
    ("Secondary Teacher", "Education", 145, "Both provinces", "DepEd NIR"),
]


def upgrade():
    op.add_column(
        "labor_signals",
        sa.Column("reporting_period", sa.String(length=40), nullable=False, server_default="Unspecified"),
    )
    op.add_column(
        "labor_signals",
        sa.Column("source_url", sa.String(length=1000), nullable=False, server_default=""),
    )
    op.add_column(
        "labor_signals",
        sa.Column("source_type", sa.String(length=20), nullable=False, server_default="unverified"),
    )
    connection = op.get_bind()
    for occupation, category, vacancies, province, source in DEMO_SIGNALS:
        connection.execute(sa.text(
            "UPDATE labor_signals SET reporting_period = 'Demo data', source_type = 'demo' "
            "WHERE occupation = :occupation AND category = :category AND vacancies = :vacancies "
            "AND province = :province AND source = :source AND reporting_period = 'Unspecified' "
            "AND source_type = 'unverified'"
        ), {
            "occupation": occupation,
            "category": category,
            "vacancies": vacancies,
            "province": province,
            "source": source,
        })


def downgrade():
    connection = op.get_bind()
    for occupation, category, vacancies, province, source in DEMO_SIGNALS:
        connection.execute(sa.text(
            "UPDATE labor_signals SET reporting_period = 'Unspecified', source_type = 'unverified' "
            "WHERE occupation = :occupation AND category = :category AND vacancies = :vacancies "
            "AND province = :province AND source = :source AND reporting_period = 'Demo data' "
            "AND source_type = 'demo'"
        ), {
            "occupation": occupation,
            "category": category,
            "vacancies": vacancies,
            "province": province,
            "source": source,
        })
    op.drop_column("labor_signals", "source_type")
    op.drop_column("labor_signals", "source_url")
    op.drop_column("labor_signals", "reporting_period")
