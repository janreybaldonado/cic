"""Backfill explicit skill tags only onto unchanged demo seed rows."""

from alembic import op
import sqlalchemy as sa

revision = "20261202_seed_skills"
down_revision = "20261202_notifications"
branch_labels = None
depends_on = None


PROGRAM_TAGS = {
    ("bsit", "BS Information Technology", 260): "software development, python, databases",
    ("bscs", "BS Computer Science", 155): "software development, python, data analysis",
    ("bsed", "BS Secondary Education", 145): "teaching, communication, curriculum design",
    ("bsee", "BS Electrical Engineering", 74): "electrical systems, engineering, safety",
    ("bshrm", "BS Hospitality Management", 115): "hospitality, customer service, food safety",
    ("bsa", "BS Accountancy", 108): "accounting, auditing, financial analysis",
    ("bsn", "BS Nursing", 138): "nursing, patient care, clinical assessment",
}

SIGNAL_TAGS = {
    ("Software Developer", "PESO Negros Occidental", 155): "software development, python, databases",
    ("Registered Nurse", "DOLE Region VI/NIR", 138): "nursing, patient care, clinical assessment",
    ("Electrical Engineer", "Industry Registry", 74): "electrical systems, engineering, safety",
    ("Secondary Teacher", "DepEd NIR", 145): "teaching, communication, curriculum design",
}


def upgrade():
    connection = op.get_bind()
    for (program_id, name, demand), tags in PROGRAM_TAGS.items():
        connection.execute(sa.text(
            "UPDATE programs SET skill_tags = :tags WHERE id = :id AND name = :name AND demand = :demand AND skill_tags = ''"
        ), {"tags": tags, "id": program_id, "name": name, "demand": demand})
    for (occupation, source, vacancies), tags in SIGNAL_TAGS.items():
        connection.execute(sa.text(
            "UPDATE labor_signals SET skill_tags = :tags WHERE occupation = :occupation AND source = :source AND vacancies = :vacancies AND skill_tags = ''"
        ), {"tags": tags, "occupation": occupation, "source": source, "vacancies": vacancies})


def downgrade():
    connection = op.get_bind()
    for (program_id, name, demand), tags in PROGRAM_TAGS.items():
        connection.execute(sa.text(
            "UPDATE programs SET skill_tags = '' WHERE id = :id AND name = :name AND demand = :demand AND skill_tags = :tags"
        ), {"id": program_id, "name": name, "demand": demand, "tags": tags})
    for (occupation, source, vacancies), tags in SIGNAL_TAGS.items():
        connection.execute(sa.text(
            "UPDATE labor_signals SET skill_tags = '' WHERE occupation = :occupation AND source = :source AND vacancies = :vacancies AND skill_tags = :tags"
        ), {"occupation": occupation, "source": source, "vacancies": vacancies, "tags": tags})
