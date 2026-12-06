import os

from sqlalchemy.orm import Session

from .analytics import DEFAULT_ANALYTICS_SETTINGS
from .auth import hash_password
from .models import Alert, Audit, EmploymentIndicator, Graduate, Institution, LaborSignal, Program, ProjectDeliverable, Student, SystemSetting, User

PRODUCTION_DEMO_USER_EMAILS = (
    "chmsu.registrar@example.test",
    "labor.analyst@example.test",
)

DEFAULT_PROJECT_DELIVERABLES = (
    (
        "data-coverage",
        "Data readiness",
        "Verify participating HEI, campus, and program coverage against the approved regional roster.",
        "Regional administrator",
    ),
    (
        "ethics-privacy",
        "Ethics and data-sharing",
        "Obtain and document required ethics, privacy, consent, and institutional data-sharing approvals.",
        "Regional administrator",
    ),
    (
        "labor-feeds",
        "Authorized labor-market feeds",
        "Confirm agency authorization, configure live feed endpoints, and verify reporting periods and provenance.",
        "Labor market analyst",
    ),
    (
        "analytics-policy",
        "Analytics and capacity policy",
        "Agree the skill taxonomy, comparison population, and capacity thresholds with the participating stakeholders.",
        "Regional administrator",
    ),
    (
        "graduate-tracing",
        "Graduate tracing",
        "Validate graduate tracer fields and establish authorized links to employment or graduate registries.",
        "HEI registrar",
    ),
    (
        "pilot-evaluation",
        "Pilot and empirical evaluation",
        "Run the approved pilot and record the evaluation method, results, limitations, and corrective actions.",
        "Project team",
    ),
    (
        "user-training",
        "Multi-campus training",
        "Train registrar and analyst users and record participating campuses and training materials.",
        "Project team",
    ),
    (
        "handover",
        "Handover and operations",
        "Document system ownership, data management, backups, monitoring, support, and handover acceptance.",
        "Project team",
    ),
)


def ensure_project_deliverables(db: Session):
    existing_ids = {row.id for row in db.query(ProjectDeliverable.id).all()}
    for deliverable_id, category, description, owner_role in DEFAULT_PROJECT_DELIVERABLES:
        if deliverable_id not in existing_ids:
            db.add(ProjectDeliverable(
                id=deliverable_id,
                category=category,
                title=category,
                description=description,
                owner_role=owner_role,
                status="Not started",
                evidence_reference="",
                notes="",
                updated_by="System",
            ))


def ensure_public_psa_nir_indicator(db: Session):
    # PSA RSSO-NIR reports approximately 2.07 million employed persons in 2025.
    # Store this official aggregate separately from job-vacancy signals; it must
    # not be interpreted as vacancies or fed into program-demand Z-scores.
    source = "PSA RSSO-NIR, 2025 Labor Force Survey (rounded estimate)"
    geography = "Negros Island Region"
    occupation_group = "All employed persons (regional total)"
    year = 2025
    exists = db.query(EmploymentIndicator.id).filter_by(
        source=source,
        geography=geography,
        occupation_group=occupation_group,
        year=year,
    ).first()
    if not exists:
        db.add(EmploymentIndicator(
            geography=geography,
            occupation_group=occupation_group,
            year=year,
            employed_persons=2_070_000,
            source=source,
            source_url="https://rssonir.psa.gov.ph/content/number-employed-persons-negros-island-region-posted-207-million-filipinos-aged-15-years-and",
            unit="persons (approx.)",
        ))


def seed_database(db: Session):
    if os.getenv("RENDER"):
        demo_users = db.query(User).filter(User.email.in_(PRODUCTION_DEMO_USER_EMAILS)).all()
        for demo_user in demo_users:
            db.add(Audit(
                actor="System",
                role="system",
                action="Removed production demo account",
                details=demo_user.email,
            ))
            db.delete(demo_user)
        if demo_users:
            db.commit()

    if db.query(Institution).first():
        ensure_project_deliverables(db)
        ensure_public_psa_nir_indicator(db)
        existing_settings = {setting.key for setting in db.query(SystemSetting).all()}
        for key, value in {
            "compliance.irb": "Pending",
            "compliance.data_privacy": "Pending",
            "compliance.consent_template": "Prepared",
            "compliance.retention_policy": "Draft",
        }.items():
            if key not in existing_settings:
                db.add(SystemSetting(key=key, value=value))
        for key, value in DEFAULT_ANALYTICS_SETTINGS.items():
            setting_key = f"analytics.{key}"
            if setting_key not in existing_settings:
                db.add(SystemSetting(key=setting_key, value=str(value)))
        db.commit()
        return
    initial_admin_password = os.getenv("INITIAL_ADMIN_PASSWORD")
    if os.getenv("RENDER") and not initial_admin_password:
        raise RuntimeError("Set INITIAL_ADMIN_PASSWORD before the production database is first initialized")
    initial_admin_password = initial_admin_password or "admin123"

    institutions = [
        Institution(id="chmsu", name="Carlos Hilado Memorial State University", province="Negros Occidental", short_name="CHMSU", campuses="Talisay Main Campus|Alijis Campus|Fortune Towne Campus|Binalbagan Campus"),
        Institution(id="norsu", name="Negros Oriental State University", province="Negros Oriental", short_name="NORSU", campuses="Main Campus"),
        Institution(id="usls", name="University of St. La Salle", province="Negros Occidental", short_name="USLS", campuses="Main Campus"),
        Institution(id="su", name="Silliman University", province="Negros Oriental", short_name="SU", campuses="Main Campus"),
    ]
    db.add_all(institutions)
    db.flush()

    db.add_all([
        Program(id="bsit", institution_id="chmsu", name="BS Information Technology", category="IT", graduates=180, employed=132, underemployed=18, enrollment=420, base_capacity=230, demand=260, skill_tags="software development, python, databases"),
        Program(id="bscs", institution_id="chmsu", name="BS Computer Science", category="IT", graduates=88, employed=70, underemployed=8, enrollment=160, base_capacity=125, demand=155, skill_tags="software development, python, data analysis"),
        Program(id="bsed", institution_id="chmsu", name="BS Secondary Education", category="Education", graduates=160, employed=112, underemployed=27, enrollment=300, base_capacity=190, demand=145, skill_tags="teaching, communication, curriculum design"),
        Program(id="bsee", institution_id="norsu", name="BS Electrical Engineering", category="Engineering", graduates=95, employed=69, underemployed=12, enrollment=180, base_capacity=110, demand=74, skill_tags="electrical systems, engineering, safety"),
        Program(id="bshrm", institution_id="usls", name="BS Hospitality Management", category="Tourism", graduates=210, employed=126, underemployed=54, enrollment=390, base_capacity=220, demand=115, skill_tags="hospitality, customer service, food safety"),
        Program(id="bsa", institution_id="usls", name="BS Accountancy", category="Business", graduates=140, employed=95, underemployed=23, enrollment=260, base_capacity=170, demand=108, skill_tags="accounting, auditing, financial analysis"),
        Program(id="bsn", institution_id="su", name="BS Nursing", category="Health", graduates=120, employed=101, underemployed=7, enrollment=240, base_capacity=150, demand=138, skill_tags="nursing, patient care, clinical assessment"),
    ])
    db.flush()
    db.add_all([
        Student(id="2026-001", name="Ana Dela Cruz", institution_id="chmsu", program_id="bsit", year_level=3, gpa=1.9, attendance=72, milestones=2, status="At Risk"),
        Student(id="2026-002", name="Marco Santos", institution_id="chmsu", program_id="bscs", year_level=4, gpa=1.7, attendance=91, milestones=4, status="Healthy"),
        Student(id="2026-003", name="Lyka Reyes", institution_id="norsu", program_id="bsee", year_level=2, gpa=2.8, attendance=68, milestones=2, status="At Risk"),
        Student(id="2026-004", name="John Paul Gomez", institution_id="chmsu", program_id="bsed", year_level=3, gpa=2.1, attendance=84, milestones=3, status="Watch"),
        Student(id="2026-005", name="Maria Torres", institution_id="usls", program_id="bsa", year_level=4, gpa=1.6, attendance=94, milestones=5, status="Healthy"),
    ])
    db.flush()
    db.add_all([
        Graduate(id="grad-1", name="Rina Mendoza", institution_id="chmsu", program_id="bsit", graduation_year=2025, employed=True, matched=True, occupation="Software Developer"),
        Graduate(id="grad-2", name="Earl Villanueva", institution_id="norsu", program_id="bsee", graduation_year=2025, employed=True, matched=False, occupation="Technical Support"),
        Graduate(id="grad-3", name="Jessa Lim", institution_id="usls", program_id="bshrm", graduation_year=2025, employed=True, matched=False, occupation="Sales Associate"),
        Graduate(id="grad-4", name="Carlo Ramos", institution_id="su", program_id="bsn", graduation_year=2025, employed=True, matched=True, occupation="Registered Nurse"),
    ])
    db.add_all([
        LaborSignal(occupation="Software Developer", category="IT", vacancies=155, monthly_growth=8.4, province="Negros Occidental", source="PESO Negros Occidental", reporting_period="Demo data", source_type="demo", skill_tags="software development, python, databases"),
        LaborSignal(occupation="Registered Nurse", category="Health", vacancies=138, monthly_growth=3.1, province="Negros Oriental", source="DOLE Region VI/NIR", reporting_period="Demo data", source_type="demo", skill_tags="nursing, patient care, clinical assessment"),
        LaborSignal(occupation="Electrical Engineer", category="Engineering", vacancies=74, monthly_growth=4.6, province="Negros Occidental", source="Industry Registry", reporting_period="Demo data", source_type="demo", skill_tags="electrical systems, engineering, safety"),
        LaborSignal(occupation="Secondary Teacher", category="Education", vacancies=145, monthly_growth=5.2, province="Both provinces", source="DepEd NIR", reporting_period="Demo data", source_type="demo", skill_tags="teaching, communication, curriculum design"),
    ])
    db.add_all([
        Alert(id="a-1", student_id="2026-001", severity="High", message="Attendance below 75% and GPA declining.", resolved=False),
        Alert(id="a-2", student_id="2026-003", severity="High", message="Critical milestone missed and low attendance.", resolved=False),
        Alert(id="a-3", student_id="2026-004", severity="Medium", message="One milestone incomplete.", resolved=False),
    ])
    users = [
        User(id="u-1", username="admin", email="nir.admin@example.test", password_hash=hash_password(initial_admin_password), name="NIR Regional Administrator", role="admin"),
    ]
    if not os.getenv("RENDER"):
        users.extend([
            User(id="u-2", username="chmsu", email="chmsu.registrar@example.test", password_hash=hash_password("chmsu123"), name="CHMSU Registrar", role="institution", institution_id="chmsu"),
            User(id="u-3", username="analyst", email="labor.analyst@example.test", password_hash=hash_password("analyst123"), name="Labor Market Analyst", role="analyst"),
        ])
    db.add_all(users)
    db.add_all([
        SystemSetting(key="compliance.irb", value="Pending"),
        SystemSetting(key="compliance.data_privacy", value="Pending"),
        SystemSetting(key="compliance.consent_template", value="Prepared"),
        SystemSetting(key="compliance.retention_policy", value="Draft"),
        *[SystemSetting(key=f"analytics.{key}", value=str(value)) for key, value in DEFAULT_ANALYTICS_SETTINGS.items()],
    ])
    ensure_project_deliverables(db)
    ensure_public_psa_nir_indicator(db)
    db.commit()
