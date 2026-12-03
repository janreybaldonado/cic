import csv
import io
import os
import unittest
from unittest.mock import MagicMock, patch

from cryptography.fernet import Fernet
from fastapi import HTTPException
from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker

os.environ["DATABASE_URL"] = "sqlite://"
os.environ["PII_ENCRYPTION_KEY"] = Fernet.generate_key().decode()
os.environ.pop("INITIAL_ADMIN_PASSWORD", None)
os.environ.pop("RENDER", None)

from app import main
from app.db import Base, SessionLocal, engine
from app.models import Alert, CapacityPlan, Graduate, Institution, LaborSignal, NotificationDelivery, Program, ProjectDeliverable, Student, User
from app.schemas import CapacityPlanApproval, CapacityPlanGenerate, GraduateCreate, LaborSignalCreate, LoginRequest, ProgramCreate, ProjectDeliverableCreate, ProjectDeliverableUpdate, SkillTagsUpdate, StudentCreate, UserCreate
from app.privacy import decrypt_contact
from app.seed import seed_database


class WorkflowTests(unittest.TestCase):
    def test_production_seed_removes_demo_users_from_existing_database(self):
        with patch.dict(os.environ, {"RENDER": "true", "INITIAL_ADMIN_PASSWORD": "production-admin-password"}):
            seed_database(self.db)

        emails = {user.email for user in self.db.query(User).all()}
        self.assertIn("nir.admin@example.test", emails)
        self.assertNotIn("chmsu.registrar@example.test", emails)
        self.assertNotIn("labor.analyst@example.test", emails)

    def test_fresh_production_seed_does_not_create_demo_users(self):
        production_engine = create_engine("sqlite://")
        Base.metadata.create_all(bind=production_engine)
        production_db = sessionmaker(bind=production_engine)()
        try:
            with patch.dict(os.environ, {"RENDER": "true", "INITIAL_ADMIN_PASSWORD": "production-admin-password"}):
                seed_database(production_db)
            self.assertEqual(
                {user.email for user in production_db.query(User).all()},
                {"nir.admin@example.test"},
            )
        finally:
            production_db.close()
            production_engine.dispose()

    def test_current_user_uses_database_role_and_rejects_deleted_accounts(self):
        token = main.create_token("u-3", "admin", "chmsu")
        credentials = HTTPAuthorizationCredentials(scheme="Bearer", credentials=token)

        user = main.current_user(credentials, self.db)
        self.assertEqual(user["role"], "analyst")
        self.assertIsNone(user["institution_id"])

        deleted_user = self.db.query(User).filter_by(id="u-3").one()
        self.db.delete(deleted_user)
        self.db.commit()
        with self.assertRaises(HTTPException) as error:
            main.current_user(credentials, self.db)
        self.assertEqual(error.exception.status_code, 401)

    def test_analyst_cannot_export_student_csv(self):
        analyst = {"id": "u-3", "role": "analyst", "institution_id": None}
        with self.assertRaises(HTTPException) as error:
            main.export_csv("students", analyst, self.db)
        self.assertEqual(error.exception.status_code, 403)

        graduate_export = main.export_csv("graduates", analyst, self.db)
        self.assertEqual(graduate_export.media_type, "text/csv")

    def test_record_update_rejects_path_and_body_id_mismatch(self):
        student = StudentCreate(
            id="renamed-student", name="Ana Dela Cruz", institution_id="chmsu", program_id="bsit",
            year_level=3, gpa=1.9, attendance=72, milestones=2,
        )
        with self.assertRaises(HTTPException) as student_error:
            main.update_student("2026-001", student, self.user, self.db)
        self.assertEqual(student_error.exception.status_code, 422)

        graduate = GraduateCreate(
            id="renamed-graduate", name="Rina Mendoza", institution_id="chmsu", program_id="bsit",
            graduation_year=2025, employed=True, matched=True, occupation="Software Developer",
        )
        with self.assertRaises(HTTPException) as graduate_error:
            main.update_graduate("grad-1", graduate, self.user, self.db)
        self.assertEqual(graduate_error.exception.status_code, 422)

    def test_degree_match_requires_employment(self):
        with self.assertRaises(ValueError):
            GraduateCreate(
                id="unemployed-match", name="Graduate Example", institution_id="chmsu",
                program_id="bsit", graduation_year=2025, employed=False, matched=True,
                occupation="Software Developer",
            )

    def test_unemployed_legacy_match_does_not_inflate_match_rate(self):
        self.db.add(Graduate(
            id="legacy-unemployed-match", name="Legacy Graduate", institution_id="chmsu",
            program_id="bsit", graduation_year=2025, employed=False, matched=True,
            occupation="Software Developer",
        ))
        self.db.commit()

        dashboard = main.dashboard(self.user, self.db)
        report = main.summary_report(self.user, self.db)
        legacy_record = next(row for row in dashboard["graduates"] if row["id"] == "legacy-unemployed-match")
        self.assertFalse(legacy_record["matched"])
        self.assertEqual(dashboard["metrics"]["graduateMatchRate"], 50)
        self.assertEqual(report["matchRate"], 50)

        with patch("app.main.StreamingResponse", side_effect=lambda chunks, **_: next(iter(chunks))):
            exported_csv = main.export_csv("graduates", self.user, self.db)
        exported_rows = list(csv.DictReader(io.StringIO(exported_csv)))
        exported_legacy_record = next(row for row in exported_rows if row["id"] == "legacy-unemployed-match")
        self.assertEqual(exported_legacy_record["matched"], "False")

    def test_alert_resolution_requires_a_boolean(self):
        with self.assertRaises(HTTPException) as error:
            main.resolve_alert("a-1", {"resolved": "false"}, self.user, self.db)
        self.assertEqual(error.exception.status_code, 422)
        self.assertFalse(self.db.query(Alert).filter_by(id="a-1").one().resolved)

    def test_delete_program_rejects_existing_capacity_plan(self):
        self.db.add(Program(
            id="empty-program", institution_id="chmsu", name="Empty Program", category="Other",
            graduates=0, employed=0, underemployed=0, enrollment=0, base_capacity=0, demand=0,
        ))
        self.db.add(CapacityPlan(
            id="plan-empty", program_id="empty-program", academic_year="2026-2027", term="First",
            proposed_capacity=0, status="Proposed", rationale="Test plan", created_by="u-1",
        ))
        self.db.commit()

        with self.assertRaises(HTTPException) as error:
            main.delete_program("empty-program", self.user, self.db)
        self.assertEqual(error.exception.status_code, 409)

    def test_delete_institution_rejects_assigned_user_accounts(self):
        self.db.add(Institution(
            id="empty-institution", name="Empty Institution", province="Negros Occidental",
            short_name="EI", campuses="",
        ))
        self.db.add(User(
            id="u-empty", username="empty-registrar", email="empty.registrar@example.test",
            password_hash="unused", name="Empty Institution Registrar", role="institution",
            institution_id="empty-institution",
        ))
        self.db.commit()

        with self.assertRaises(HTTPException) as error:
            main.delete_institution("empty-institution", self.user, self.db)
        self.assertEqual(error.exception.status_code, 409)

    def test_seed_database_inserts_alerts_after_students_with_foreign_keys_enabled(self):
        seed_engine = create_engine("sqlite://")

        @event.listens_for(seed_engine, "connect")
        def enable_foreign_keys(connection, _):
            connection.execute("PRAGMA foreign_keys=ON")

        Base.metadata.create_all(bind=seed_engine)
        seed_db = sessionmaker(bind=seed_engine)()
        try:
            seed_database(seed_db)
            self.assertEqual(seed_db.query(Alert).count(), 3)
        finally:
            seed_db.close()
            seed_engine.dispose()

    def setUp(self):
        Base.metadata.drop_all(bind=engine)
        Base.metadata.create_all(bind=engine)
        self.db = SessionLocal()
        seed_database(self.db)
        self.user = {"id": "u-1", "role": "admin", "institution_id": None}

    def tearDown(self):
        self.db.close()
        engine.dispose()

    def test_capacity_tracer_and_consent_gated_retention_workflows(self):
        program = ProgramCreate(
            id="new-program",
            institution_id="chmsu",
            name="Applied Computing",
            category="IT",
            graduates=10,
            employed=8,
            underemployed=1,
            enrollment=30,
            base_capacity=35,
            demand=25,
            skill_tags="Python, SQL",
        )
        self.assertEqual(main.create_program(program, self.user, self.db)["id"], "new-program")
        tags = main.update_program_skills("new-program", SkillTagsUpdate(skill_tags="Python, SQL, Data analysis"), self.user, self.db)
        self.assertEqual(tags["skillTags"], ["python", "sql", "data analysis"])

        signal = LaborSignalCreate(
            occupation="Application Developer",
            category="IT",
            vacancies=25,
            monthly_growth=2,
            province="Negros Occidental",
            source="Authorized test registry",
            skill_tags="Python, SQL",
        )
        main.add_labor_signal(signal, self.user, self.db)

        graduate = GraduateCreate(
            id="workflow-grad",
            name="Graduate Example",
            institution_id="chmsu",
            program_id="new-program",
            graduation_year=2025,
            employed=True,
            matched=False,
            occupation="Application Developer",
            skill_tags="Python",
        )
        main.create_graduate(graduate, self.user, self.db)
        matches = main.tracer_matches(self.user, self.db)
        graduate_match = next(row for row in matches if row["graduateId"] == "workflow-grad")
        self.assertEqual(graduate_match["candidates"][0]["matchType"], "occupation")
        self.assertTrue(graduate_match["candidates"][0]["reviewRequired"])
        dashboard = main.dashboard(self.user, self.db)
        self.assertEqual(dashboard["zScoreAnalytics"]["comparisonGroup"], "All configured NIR degree programs")
        program_score = next(row for row in dashboard["recommendations"] if row["id"] == "new-program")
        self.assertEqual(program_score["matchedSkills"], ["python", "sql"])

        student = StudentCreate(
            id="workflow-student",
            name="Student Example",
            institution_id="chmsu",
            program_id="new-program",
            year_level=2,
            gpa=3.0,
            attendance=60,
            milestones=1,
            contact_email="student@example.test",
            contact_phone="+15005550006",
            notification_consent=True,
        )
        with patch.dict(os.environ, {"SMTP_HOST": "", "SMTP_FROM": "", "SMS_API_URL": "", "SMS_API_KEY": ""}):
            created = main.create_student(student, self.user, self.db)
        self.assertTrue(created["alertCreated"])
        self.assertEqual({row["status"] for row in created["notifications"]}, {"Pending"})
        stored_student = self.db.query(Student).filter_by(id="workflow-student").one()
        self.assertNotEqual(stored_student.contact_email_enc, "student@example.test")
        self.assertEqual(decrypt_contact(stored_student.contact_email_enc), "student@example.test")
        self.assertEqual(self.db.query(NotificationDelivery).filter_by(student_id="workflow-student").count(), 2)

        generated = main.generate_capacity_plans(
            CapacityPlanGenerate(academic_year="2026-2027", term="1st Semester"),
            self.user,
            self.db,
        )
        self.assertEqual(generated["created"], 8)
        plan = next(row for row in generated["plans"] if row["programId"] == "new-program")
        approved = main.approve_capacity_plan(plan["id"], CapacityPlanApproval(approved_capacity=plan["proposedCapacity"]), self.user, self.db)
        self.assertEqual(approved["status"], "Approved")

    def test_labor_signal_csv_replaces_uploaded_source_snapshot(self):
        first_csv = (
            "\ufeffoccupation,category,vacancies,province,source,reporting_period,monthly_growth,skill_tags,source_url\r\n"
            "Data Analyst,IT,12,Negros Occidental,Authorized Test Registry,2026-Q1,2.5,SQL,https://example.test/report\r\n"
            "Network Technician,IT,8,Negros Oriental,Authorized Test Registry,2026-Q1,,,\r\n"
        )
        first_result = main.import_labor_signals_csv(first_csv, self.user, self.db)
        self.assertEqual(first_result, {"imported": 2, "updated": 0, "removed": 0, "total": 2})

        updated_csv = (
            "occupation,category,vacancies,province,source,reporting_period,monthly_growth,skill_tags,source_url\n"
            "Data Analyst,IT,20,Negros Occidental,Authorized Test Registry,2026-Q2,,,\n"
        )
        updated_result = main.import_labor_signals_csv(updated_csv, self.user, self.db)
        self.assertEqual(updated_result, {"imported": 0, "updated": 1, "removed": 1, "total": 1})
        uploaded = self.db.query(LaborSignal).filter_by(source="Authorized Test Registry", source_type="uploaded").all()
        self.assertEqual(len(uploaded), 1)
        self.assertEqual(uploaded[0].vacancies, 20)
        self.assertEqual(uploaded[0].monthly_growth, 0)
        self.assertEqual(uploaded[0].reporting_period, "2026-Q2")
        self.assertEqual(uploaded[0].source_url, "")

    def test_labor_signal_csv_rejects_bad_rows_and_personal_data_columns_atomically(self):
        valid_csv = (
            "occupation,category,vacancies,province,source,reporting_period\n"
            "Data Analyst,IT,12,Negros Occidental,Authorized Test Registry,2026-Q1\n"
        )
        main.import_labor_signals_csv(valid_csv, self.user, self.db)
        invalid_row_csv = (
            "occupation,category,vacancies,province,source,reporting_period\n"
            "Data Analyst,IT,99,Negros Occidental,Authorized Test Registry,2026-Q2\n"
            "Network Technician,IT,not-a-number,Negros Oriental,Authorized Test Registry,2026-Q2\n"
        )
        with self.assertRaises(HTTPException) as row_error:
            main.import_labor_signals_csv(invalid_row_csv, self.user, self.db)
        self.assertIn("row 3", row_error.exception.detail)
        uploaded = self.db.query(LaborSignal).filter_by(source="Authorized Test Registry", source_type="uploaded").all()
        self.assertEqual(len(uploaded), 1)
        self.assertEqual(uploaded[0].vacancies, 12)
        self.assertEqual(uploaded[0].reporting_period, "2026-Q1")

        personal_data_csv = valid_csv.replace("reporting_period\n", "reporting_period,email\n")
        with self.assertRaises(HTTPException) as header_error:
            main.import_labor_signals_csv(personal_data_csv, self.user, self.db)
        self.assertIn("Unsupported CSV columns: email", header_error.exception.detail)

    def test_labor_feed_sync_updates_reporting_period_without_duplicate_signals(self):
        response = MagicMock()
        response.status = 200
        response.__enter__.return_value = response
        response.__exit__.return_value = None

        for period in ("2026-Q1", "2026-Q2"):
            response.read.return_value = (
                '[{"occupation":"Data Analyst","category":"IT","vacancies":12,'
                f'"province":"Negros Occidental","reporting_period":"{period}"}}]'
            ).encode()
            with patch.dict(os.environ, {"PESO_FEED_URL": "https://feed.example.test", "PESO_FEED_API_KEY": ""}):
                with patch("app.main.urllib.request.urlopen", return_value=response):
                    result = main.sync_labor_feed("peso", self.user, self.db)
            if period == "2026-Q1":
                self.assertEqual(result, {"provider": "PESO", "imported": 1, "updated": 0})
            else:
                self.assertEqual(result, {"provider": "PESO", "imported": 0, "updated": 1})

        feed_signals = self.db.query(LaborSignal).filter_by(source="PESO", source_type="feed").all()
        self.assertEqual(len(feed_signals), 1)
        self.assertEqual(feed_signals[0].reporting_period, "2026-Q2")

    def test_pilot_user_roles_are_scoped_to_their_workflows(self):
        institution_user = {"id": "chmsu-user", "role": "institution", "institution_id": "chmsu"}
        institution_students = main.students(institution_user, self.db)
        self.assertTrue(all(row["institutionId"] == "chmsu" for row in institution_students))

        other_program = self.db.query(Program).filter(Program.institution_id != "chmsu").first()
        self.assertIsNotNone(other_program)
        cross_institution_student = StudentCreate(
            id="cross-institution-student",
            name="Unauthorized Example",
            institution_id=other_program.institution_id,
            program_id=other_program.id,
            year_level=1,
            gpa=3.0,
            attendance=80,
            milestones=3,
        )
        with self.assertRaises(HTTPException) as scope_error:
            main.create_student(cross_institution_student, institution_user, self.db)
        self.assertEqual(scope_error.exception.status_code, 403)

        analyst = {"id": "analyst-user", "role": "analyst", "institution_id": None}
        with self.assertRaises(HTTPException) as student_access_error:
            main.students(analyst, self.db)
        self.assertEqual(student_access_error.exception.status_code, 403)
        analyst_dashboard = main.dashboard(analyst, self.db)
        self.assertEqual(analyst_dashboard["alerts"], [])
        self.assertGreater(analyst_dashboard["metrics"]["openAlerts"], 0)
        with self.assertRaises(HTTPException) as account_access_error:
            main.create_user(
                UserCreate(email="other-admin@example.test", password="long-test-password", name="Test User", role="analyst"),
                analyst,
                self.db,
            )
        self.assertEqual(account_access_error.exception.status_code, 403)

        csv_result = main.import_csv(
            "labor-signals",
            {"csv": "occupation,category,vacancies,province,source,reporting_period\nAnalyst,IT,3,Negros Occidental,Pilot Source,2026-Q1\n"},
            analyst,
            self.db,
        )
        self.assertEqual(csv_result["imported"], 1)
        with self.assertRaises(HTTPException) as import_access_error:
            main.import_csv(
                "labor-signals",
                {"csv": "occupation,category,vacancies,province,source,reporting_period\nAnalyst,IT,3,Negros Occidental,Pilot Source,2026-Q1\n"},
                institution_user,
                self.db,
            )
        self.assertEqual(import_access_error.exception.status_code, 403)

    def test_admin_must_assign_institution_registrar_to_existing_institution(self):
        body = UserCreate(
            email="pilot.registrar@example.test",
            password="long-test-password",
            name="Pilot Registrar",
            role="institution",
            institution_id="chmsu",
        )
        result = main.create_user(body, self.user, self.db)
        account = self.db.query(User).filter_by(email="pilot.registrar@example.test").one()
        self.assertEqual(result["role"], "institution")
        self.assertEqual(account.institution_id, "chmsu")

        unassigned = UserCreate(
            email="unassigned@example.test",
            password="long-test-password",
            name="Unassigned User",
            role="institution",
        )
        with self.assertRaises(HTTPException) as assignment_error:
            main.create_user(unassigned, self.user, self.db)
        self.assertEqual(assignment_error.exception.status_code, 422)

    def test_login_accepts_case_insensitive_email(self):
        response = main.login(
            LoginRequest(email="CHMSU.REGISTRAR@EXAMPLE.TEST", password="chmsu123"),
            self.db,
        )
        self.assertEqual(response["user"]["email"], "chmsu.registrar@example.test")
        self.assertEqual(response["user"]["role"], "institution")

    def test_project_deliverables_are_seeded_idempotently_and_visible_to_project_roles(self):
        deliverables = main.list_project_deliverables(
            {"id": "analyst-user", "role": "analyst", "institution_id": None},
            self.db,
        )
        self.assertEqual(len(deliverables), 8)
        self.assertTrue(all(item["status"] == "Not started" for item in deliverables))

        seed_database(self.db)
        self.assertEqual(self.db.query(ProjectDeliverable).count(), 8)

    def test_project_deliverables_require_admin_and_evidence_for_submission(self):
        analyst = {"id": "analyst-user", "role": "analyst", "institution_id": None}
        task = self.db.query(ProjectDeliverable).filter_by(id="ethics-privacy").one()
        with self.assertRaises(HTTPException) as forbidden:
            main.update_project_deliverable(task.id, ProjectDeliverableUpdate(status="In progress"), analyst, self.db)
        self.assertEqual(forbidden.exception.status_code, 403)

        with self.assertRaises(HTTPException) as missing_evidence:
            main.update_project_deliverable(task.id, ProjectDeliverableUpdate(status="Verified"), self.user, self.db)
        self.assertEqual(missing_evidence.exception.status_code, 422)

        with self.assertRaises(HTTPException) as null_status:
            main.update_project_deliverable(task.id, ProjectDeliverableUpdate(status=None), self.user, self.db)
        self.assertEqual(null_status.exception.status_code, 422)

        cleared_notes = main.update_project_deliverable(
            task.id,
            ProjectDeliverableUpdate(notes=None),
            self.user,
            self.db,
        )
        self.assertEqual(cleared_notes["notes"], "")

        updated = main.update_project_deliverable(
            task.id,
            ProjectDeliverableUpdate(
                status="Verified",
                evidence_reference="Approval record reviewed by project administrator",
            ),
            self.user,
            self.db,
        )
        self.assertEqual(updated["status"], "Verified")
        self.assertEqual(updated["evidenceReference"], "Approval record reviewed by project administrator")

    def test_project_deliverable_routes_are_registered(self):
        routes = main.app.openapi()["paths"]
        self.assertIn("get", routes["/api/project-deliverables"])
        self.assertIn("post", routes["/api/project-deliverables"])
        self.assertIn("patch", routes["/api/project-deliverables/{deliverable_id}"])

    def test_project_deliverable_creation_records_due_date_and_rejects_empty_titles(self):
        created = main.create_project_deliverable(
            ProjectDeliverableCreate(
                category="Evaluation",
                title="Usability study",
                description="Record the approved pilot evaluation results.",
                owner_role="Project team",
                target_date="2027-01-15",
            ),
            self.user,
            self.db,
        )
        self.assertEqual(created["targetDate"], "2027-01-15")
        self.assertEqual(created["status"], "Not started")

        with self.assertRaises(ValueError):
            ProjectDeliverableCreate(
                category=" ",
                title=" ",
                description=" ",
            )


if __name__ == "__main__":
    unittest.main()
