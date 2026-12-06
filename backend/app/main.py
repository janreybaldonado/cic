import csv
import hashlib
import hmac
import io
import logging
import json
import os
import re
from pathlib import Path
import smtplib
import ssl
import uuid
import urllib.error
import urllib.request
from datetime import datetime, timezone
from email.message import EmailMessage
from urllib.parse import urlparse

from fastapi import Depends, FastAPI, HTTPException, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from dotenv import load_dotenv
from jose import JWTError, jwt
from pydantic import ValidationError
from sqlalchemy import func
from sqlalchemy.orm import Session

load_dotenv(Path(__file__).resolve().parents[2] / ".env")

from .analytics import DEFAULT_ANALYTICS_SETTINGS, aggregate_program_demand, calculate_skill_zscores, calculate_standard_deviation, calculate_z_score, current_labor_signals, normalize_skill_tags, recommend_capacity
from .auth import SECRET_KEY, ALGORITHM, create_token, hash_password, verify_password
from .db import Base, SessionLocal, engine, get_db
from .geography import canonical_nir_geography
from .models import Alert, Audit, CapacityPlan, EmploymentIndicator, Graduate, Institution, Intervention, LaborSignal, NotificationDelivery, Program, ProjectDeliverable, Student, SystemSetting, User
from .privacy import decrypt_contact, encrypt_contact
from .schemas import AccountEmailUpdate, AlertCreate, AnalyticsSettingsUpdate, CapacityPlanApproval, CapacityPlanGenerate, EmploymentIndicatorCreate, GraduateCreate, InstitutionCreate, InterventionCreate, InterventionUpdate, LaborSignalCreate, LoginRequest, PasswordChange, PasswordResetConfirm, PasswordResetRequest, ProgramCreate, ProjectDeliverableCreate, ProjectDeliverableUpdate, SkillTagsUpdate, StudentCreate, UserCreate
from .seed import seed_database

if engine.dialect.name == "sqlite":
    Base.metadata.create_all(bind=engine)
with SessionLocal() as db:
    seed_database(db)

app = FastAPI(title="NIR Graduate Supply and Demand API", version="1.0.0")
logger = logging.getLogger(__name__)
allowed_origins = []
for origin in os.getenv("FRONTEND_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173").split(","):
    origin = origin.strip()
    if origin and not origin.startswith("http"):
        origin = f"https://{origin}"
    if origin:
        allowed_origins.append(origin)
app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
security = HTTPBearer()


def current_user(
    credentials: HTTPAuthorizationCredentials = Depends(security),
    db: Session = Depends(get_db),
):
    try:
        payload = jwt.decode(credentials.credentials, SECRET_KEY, algorithms=[ALGORITHM])
    except JWTError as exc:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or expired token") from exc
    user_id = payload.get("sub")
    if not isinstance(user_id, str) or not user_id:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or expired token")
    account = db.query(User).filter(User.id == user_id).first()
    if not account:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Account no longer exists")
    return {
        "id": account.id,
        "role": account.role,
        "institution_id": account.institution_id,
    }


def require_roles(user: dict, roles: set[str]):
    if user["role"] not in roles:
        raise HTTPException(status_code=403, detail="Insufficient permissions")


def scoped_institution_ids(db: Session, user: dict) -> list[str]:
    if user["role"] == "institution":
        return [user["institution_id"]]
    return [row.id for row in db.query(Institution).all()]


def ensure_user_can_edit_institution(user: dict, institution_id: str):
    if user["role"] == "institution" and user.get("institution_id") != institution_id:
        raise HTTPException(status_code=403, detail="You may only manage records for your institution")


def validate_program_institution(db: Session, program_id: str, institution_id: str):
    program = db.query(Program).filter(Program.id == program_id, Program.institution_id == institution_id).first()
    if not program:
        raise HTTPException(status_code=422, detail="Program does not belong to the selected institution")


def audit(db: Session, user: dict, action: str, details: str):
    user_name = db.query(User).filter(User.id == user["id"]).first()
    db.add(Audit(actor=user_name.name if user_name else "System", role=user["role"], action=action, details=details))
    db.commit()


def get_analytics_settings(db: Session) -> dict:
    rows = db.query(SystemSetting).filter(SystemSetting.key.like("analytics.%")).all()
    stored = {row.key.removeprefix("analytics."): row.value for row in rows}
    settings = dict(DEFAULT_ANALYTICS_SETTINGS)
    for key, default in settings.items():
        raw = stored.get(key)
        if raw is None:
            continue
        try:
            settings[key] = raw if isinstance(default, str) else float(raw)
        except (TypeError, ValueError):
            continue
    return settings


def is_secure_feed_endpoint(value: str) -> bool:
    try:
        parsed = urlparse(value)
        return parsed.scheme == "https" and bool(parsed.hostname) and parsed.username is None and parsed.password is None
    except ValueError:
        return False


def assess_student_risk(db: Session, student: Student) -> bool:
    issues = []
    if student.attendance < 75:
        issues.append("Attendance below 75%")
    if student.gpa > 2.5:
        issues.append("GPA requires academic intervention")
    if student.milestones < 3:
        issues.append("Milestone progress is low")

    if not issues:
        student.status = "Healthy"
        return False

    severity = "High" if len(issues) >= 2 else "Medium"
    student.status = "At Risk" if len(issues) >= 2 else "Watch"
    alert = db.query(Alert).filter(Alert.student_id == student.id, Alert.resolved.is_(False)).first()
    message = " and ".join(issues) + "."
    if alert:
        alert.severity = severity
        alert.message = message
        return False

    db.add(Alert(
        id=f"alert-{uuid.uuid4().hex}",
        student_id=student.id,
        severity=severity,
        message=message,
        resolved=False,
    ))
    return True


def student_values(body: StudentCreate) -> dict:
    values = body.model_dump()
    email = values.pop("contact_email")
    phone = values.pop("contact_phone")
    values["contact_email_enc"] = encrypt_contact(email)
    values["contact_phone_enc"] = encrypt_contact(phone)
    return values


def deliver_notification(db: Session, alert: Alert, student: Student) -> list[dict]:
    if not student.notification_consent:
        return []

    message = f"Your institution has flagged a student-support concern: {alert.message} Contact your registrar or adviser for assistance."
    deliveries = []
    channels = (
        ("email", student.contact_email_enc, (os.getenv("BREVO_API_KEY") and os.getenv("BREVO_FROM")) or (os.getenv("SMTP_HOST") and os.getenv("SMTP_FROM"))),
        ("sms", student.contact_phone_enc, os.getenv("SMS_API_URL") and os.getenv("SMS_API_KEY")),
    )
    for channel, encrypted_contact, configured in channels:
        if not encrypted_contact:
            continue
        delivery = db.query(NotificationDelivery).filter(
            NotificationDelivery.alert_id == alert.id,
            NotificationDelivery.channel == channel,
        ).first()
        if delivery and delivery.status == "Sent":
            deliveries.append({"channel": channel, "status": delivery.status})
            continue
        if not delivery:
            delivery = NotificationDelivery(
                id=f"delivery-{uuid.uuid4().hex}",
                alert_id=alert.id,
                student_id=student.id,
                channel=channel,
                status="Pending",
                result="",
                attempt_count=0,
            )
            db.add(delivery)
            db.commit()
        if not configured:
            delivery.status = "Pending"
            delivery.result = f"{channel.upper()} provider is not configured"
            db.commit()
            deliveries.append({"channel": channel, "status": delivery.status, "detail": delivery.result})
            continue
        try:
            recipient = decrypt_contact(encrypted_contact)
            if channel == "email":
                if not send_account_email(recipient, "Student support alert", message):
                    raise RuntimeError("Email provider delivery failed")
            else:
                sms_url = os.getenv("SMS_API_URL", "")
                if urlparse(sms_url).scheme != "https":
                    raise ValueError("SMS_API_URL must use HTTPS")
                request = urllib.request.Request(
                    sms_url,
                    data=json.dumps({"to": recipient, "message": message}).encode("utf-8"),
                    headers={
                        "Accept": "application/json",
                        "Content-Type": "application/json",
                        "Authorization": f"Bearer {os.getenv('SMS_API_KEY', '')}",
                    },
                    method="POST",
                )
                with urllib.request.urlopen(request, timeout=15) as response:
                    if not 200 <= response.status < 300:
                        raise urllib.error.HTTPError(sms_url, response.status, "SMS provider rejected request", response.headers, None)
            delivery.status = "Sent"
            delivery.result = "Provider accepted delivery"
        except (OSError, ValueError, RuntimeError, smtplib.SMTPException, urllib.error.URLError) as exc:
            delivery.status = "Failed"
            delivery.result = type(exc).__name__
        delivery.attempt_count += 1
        db.commit()
        deliveries.append({"channel": channel, "status": delivery.status, "detail": delivery.result})
    return deliveries


@app.post("/api/auth/login")
def login(body: LoginRequest, db: Session = Depends(get_db)):
    user = db.query(User).filter(User.email == body.email).first()
    if not user or not verify_password(body.password, user.password_hash):
        raise HTTPException(status_code=401, detail="Invalid email or password")
    audit(db, {"id": user.id, "role": user.role}, "Signed in", "Web application session created")
    token = create_token(user.id, user.role, user.institution_id)
    return {
        "token": token,
        "user": {"id": user.id, "email": user.email, "name": user.name, "role": user.role, "institutionId": user.institution_id},
    }


@app.get("/api/users")
def list_users(user: dict = Depends(current_user), db: Session = Depends(get_db)):
    require_roles(user, {"admin"})
    return [{"id": row.id, "email": row.email, "name": row.name, "role": row.role, "institutionId": row.institution_id} for row in db.query(User).all()]


@app.post("/api/users", status_code=201)
def create_user(body: UserCreate, user: dict = Depends(current_user), db: Session = Depends(get_db)):
    require_roles(user, {"admin"})
    if body.role not in {"admin", "institution", "analyst"}:
        raise HTTPException(status_code=422, detail="Role must be admin, institution, or analyst")
    if db.query(User).filter(User.email == body.email).first():
        raise HTTPException(status_code=409, detail="Email already has an account")
    if body.role == "institution" and not db.query(Institution).filter(Institution.id == body.institution_id).first():
        raise HTTPException(status_code=422, detail="Institution users must be assigned to an existing institution")
    if body.role != "institution" and body.institution_id:
        raise HTTPException(status_code=422, detail="Only institution users may have an institution assignment")
    email_ready = bool((os.getenv("BREVO_API_KEY") and os.getenv("BREVO_FROM")) or all(os.getenv(key) for key in ("SMTP_HOST", "SMTP_FROM", "SMTP_USERNAME", "SMTP_PASSWORD")))
    frontend_origin = next((origin.strip().rstrip("/") for origin in os.getenv("FRONTEND_ORIGINS", "").split(",") if origin.strip()), "")
    if not email_ready or not frontend_origin:
        raise HTTPException(status_code=503, detail="Account setup email is not configured. Configure the email provider and FRONTEND_ORIGINS, then try again.")
    temporary_hash = hash_password(uuid.uuid4().hex + uuid.uuid4().hex)
    row = User(id=f"user-{os.urandom(8).hex()}", username=body.email, email=body.email, password_hash=temporary_hash, name=body.name, role=body.role, institution_id=body.institution_id)
    db.add(row)
    db.commit()
    setup_token = jwt.encode({
        "sub": row.id,
        "purpose": "account-setup",
        "password_version": hashlib.sha256(row.password_hash.encode("utf-8")).hexdigest(),
        "exp": datetime.now(timezone.utc).timestamp() + 48 * 60 * 60,
    }, SECRET_KEY, algorithm=ALGORITHM)
    setup_link = f"{frontend_origin}/#setup={setup_token}"
    email_sent = send_account_email(
        row.email,
        "Set up your NIR GSDS account",
        f"Hello {row.name},\n\nAn account was created for you in the NIR Graduate Supply and Demand system as {row.role}.\n\nUse this one-time link within 48 hours to choose your password:\n{setup_link}\n\nAfter setting your password, sign in at {frontend_origin}. If you were not expecting this invitation, contact your system administrator.",
    )
    if not email_sent:
        db.delete(row)
        db.commit()
        logger.error("Account setup email delivery failed; created account rolled back (role=%s)", body.role)
        raise HTTPException(status_code=502, detail="Could not deliver the account setup email. No account was created; verify email provider settings and try again.")
    audit(db, user, "Created user account", f"{row.email} ({row.role})")
    return {"id": row.id, "email": row.email, "role": row.role, "invitation_sent": True, "expires_in_hours": 48}


@app.put("/api/auth/password")
def change_password(body: PasswordChange, user: dict = Depends(current_user), db: Session = Depends(get_db)):
    row = db.query(User).filter(User.id == user["id"]).first()
    if not row or not verify_password(body.current_password, row.password_hash):
        raise HTTPException(status_code=401, detail="Current password is incorrect")
    row.password_hash = hash_password(body.new_password)
    db.commit()
    audit(db, user, "Changed account password", row.email)
    return {"success": True}


@app.put("/api/auth/email")
def change_email(body: AccountEmailUpdate, user: dict = Depends(current_user), db: Session = Depends(get_db)):
    row = db.query(User).filter(User.id == user["id"]).first()
    if not row or not verify_password(body.current_password, row.password_hash):
        raise HTTPException(status_code=401, detail="Current password is incorrect")
    existing = db.query(User).filter(User.email == body.email, User.id != row.id).first()
    if existing:
        raise HTTPException(status_code=409, detail="Email already has an account")
    previous_email = row.email
    row.email = body.email
    row.username = body.email
    db.commit()
    audit(db, user, "Changed account email", f"{previous_email} -> {row.email}")
    return {"email": row.email}


def send_account_email(recipient: str, subject: str, content: str):
    brevo_api_key = os.getenv("BREVO_API_KEY", "")
    brevo_sender = os.getenv("BREVO_FROM", "")
    if brevo_api_key and brevo_sender:
        request = urllib.request.Request(
            "https://api.brevo.com/v3/smtp/email",
            data=json.dumps({
                "sender": {"name": "NIR Graduate Supply and Demand", "email": brevo_sender},
                "to": [{"email": recipient}],
                "subject": subject,
                "textContent": content,
            }).encode("utf-8"),
            headers={
                "accept": "application/json",
                "api-key": brevo_api_key,
                "content-type": "application/json",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=15) as response:
                if 200 <= response.status < 300:
                    return True
                logger.warning("Brevo email API returned HTTP %s", response.status)
                return False
        except urllib.error.HTTPError as exc:
            logger.warning("Brevo email API rejected delivery (HTTP %s)", exc.code)
            return False
        except (OSError, ValueError, urllib.error.URLError) as exc:
            logger.warning("Brevo email delivery failed (%s)", type(exc).__name__)
            return False

    host = os.getenv("SMTP_HOST", "")
    sender = os.getenv("SMTP_FROM", "")
    username = os.getenv("SMTP_USERNAME", "")
    password = os.getenv("SMTP_PASSWORD", "")
    if not host or not sender or not username or not password:
        logger.warning("Account email was not sent because SMTP settings are incomplete")
        return False
    port = int(os.getenv("SMTP_PORT", "587"))
    mail = EmailMessage()
    mail["Subject"] = subject
    mail["From"] = sender
    mail["To"] = recipient
    mail.set_content(content)
    try:
        if port == 465:
            with smtplib.SMTP_SSL(host, port, timeout=15, context=ssl.create_default_context()) as client:
                if os.getenv("SMTP_USERNAME"):
                    client.login(username, password)
                client.send_message(mail)
        else:
            with smtplib.SMTP(host, port, timeout=15) as client:
                client.starttls(context=ssl.create_default_context())
                if os.getenv("SMTP_USERNAME"):
                    client.login(username, password)
                client.send_message(mail)
        return True
    except (OSError, ValueError, smtplib.SMTPException) as exc:
        logger.warning("Account email delivery failed (%s)", type(exc).__name__)
        return False


@app.post("/api/auth/password-reset/request")
def request_password_reset(body: PasswordResetRequest, db: Session = Depends(get_db)):
    cooldown_seconds = 60
    now = datetime.now(timezone.utc).timestamp()
    cooldown_key = "password_reset_request:" + hmac.new(SECRET_KEY.encode("utf-8"), body.email.encode("utf-8"), hashlib.sha256).hexdigest()
    cooldown = db.query(SystemSetting).filter(SystemSetting.key == cooldown_key).first()
    if cooldown:
        try:
            remaining = cooldown_seconds - int(now - float(cooldown.value))
        except (TypeError, ValueError):
            remaining = 0
        if remaining > 0:
            logger.info("Password reset request suppressed by resend cooldown")
            return {
                "message": "If an account matches that email and email delivery is configured, a password reset link will be sent.",
                "retry_after_seconds": remaining,
            }
        cooldown.value = str(now)
    else:
        cooldown = SystemSetting(key=cooldown_key, value=str(now))
        db.add(cooldown)
    db.commit()

    # PasswordResetRequest case-folds addresses; compare against the stored
    # address the same way so mixed-case account emails still resolve.
    account = db.query(User).filter(func.lower(User.email) == body.email).first()
    brevo_configured = os.getenv("BREVO_API_KEY") and os.getenv("BREVO_FROM")
    smtp_configured = all(os.getenv(key) for key in ("SMTP_HOST", "SMTP_FROM", "SMTP_USERNAME", "SMTP_PASSWORD"))
    delivery_attempted = False
    delivery_succeeded = False
    if account and (brevo_configured or smtp_configured):
        token = jwt.encode({
            "sub": account.id,
            "purpose": "password-reset",
            "password_version": hashlib.sha256(account.password_hash.encode("utf-8")).hexdigest(),
            "exp": datetime.now(timezone.utc).timestamp() + 1800,
        }, SECRET_KEY, algorithm=ALGORITHM)
        frontend_origin = next((origin.strip().rstrip("/") for origin in os.getenv("FRONTEND_ORIGINS", "").split(",") if origin.strip()), "")
        if frontend_origin:
            reset_link = f"{frontend_origin}/#reset={token}"
            delivery_attempted = True
            delivery_succeeded = send_account_email(
                account.email,
                "Reset your NIR GSDS password",
                f"A password reset was requested for your NIR Graduate Supply and Demand account.\n\nUse this one-time link within 30 minutes to choose a new password:\n{reset_link}\n\nIf you did not request this, you can ignore this email.",
            )
    if not account:
        logger.info("Password reset email skipped: no matching account")
    elif not (brevo_configured or smtp_configured):
        logger.warning("Password reset email skipped: no email provider configured")
    elif not frontend_origin:
        logger.warning("Password reset email skipped: FRONTEND_ORIGINS is not configured")
    else:
        logger.info("Password reset email delivery finished (attempted=%s, succeeded=%s, provider=%s)", delivery_attempted, delivery_succeeded, "brevo" if brevo_configured else "smtp")
    return {
        "message": "If an account matches that email and email delivery is configured, a password reset link will be sent.",
        "retry_after_seconds": cooldown_seconds,
    }


@app.post("/api/auth/password-reset/confirm")
def confirm_password_reset(body: PasswordResetConfirm, db: Session = Depends(get_db)):
    try:
        payload = jwt.decode(body.token, SECRET_KEY, algorithms=[ALGORITHM])
    except JWTError as exc:
        raise HTTPException(status_code=400, detail="Reset link is invalid or expired") from exc
    if payload.get("purpose") not in {"password-reset", "account-setup"} or not isinstance(payload.get("sub"), str):
        raise HTTPException(status_code=400, detail="Reset link is invalid or expired")
    account = db.query(User).filter(User.id == payload["sub"]).first()
    password_version = hashlib.sha256(account.password_hash.encode("utf-8")).hexdigest() if account else None
    if not account or payload.get("password_version") != password_version:
        raise HTTPException(status_code=400, detail="Reset link is invalid or expired")
    account.password_hash = hash_password(body.new_password)
    db.commit()
    action = "Activate invited account" if payload.get("purpose") == "account-setup" else "Reset account password"
    audit(db, {"id": account.id, "role": account.role}, action, "One-time password link used")
    return {"success": True}


@app.delete("/api/users/{user_id}", status_code=204)
def delete_user(user_id: str, user: dict = Depends(current_user), db: Session = Depends(get_db)):
    require_roles(user, {"admin"})
    row = db.query(User).filter(User.id == user_id).first()
    if not row:
        raise HTTPException(status_code=404, detail="User not found")
    if row.id == user["id"]:
        raise HTTPException(status_code=409, detail="You cannot delete your own account")
    if row.role == "admin" and db.query(User).filter(User.role == "admin").count() <= 1:
        raise HTTPException(status_code=409, detail="At least one regional administrator account must remain")
    email = row.email
    db.delete(row)
    db.commit()
    audit(db, user, "Deleted user account", email)
    return


@app.get("/api/dashboard")
def dashboard(user: dict = Depends(current_user), db: Session = Depends(get_db)):
    require_roles(user, {"admin", "analyst", "institution"})
    institution_ids = scoped_institution_ids(db, user)
    institutions = db.query(Institution).filter(Institution.id.in_(institution_ids)).all()
    programs = db.query(Program).filter(Program.institution_id.in_(institution_ids)).all()
    students = db.query(Student).filter(Student.institution_id.in_(institution_ids)).all()
    graduates = db.query(Graduate).filter(Graduate.institution_id.in_(institution_ids)).all()
    alerts = db.query(Alert).join(Student, Alert.student_id == Student.id).filter(Student.institution_id.in_(institution_ids)).all()
    employed = sum(1 for graduate in graduates if graduate.employed)
    matched = sum(1 for graduate in graduates if graduate.employed and graduate.matched)

    # Use every configured NIR program even for institution-scoped logins.
    regional_programs = db.query(Program).all()
    regional_signals = db.query(LaborSignal).all()
    active_vacancy_signals = current_labor_signals(regional_signals)
    program_demand = aggregate_program_demand(regional_programs, regional_signals)
    settings = get_analytics_settings(db)
    demand_values = [program_demand[program.id]["demand"] for program in regional_programs]
    demand_mean = sum(demand_values) / len(demand_values) if demand_values else 0
    demand_sd = calculate_standard_deviation(demand_values, settings["demand_z_score_method"])
    skill_analytics = calculate_skill_zscores(regional_programs, active_vacancy_signals, settings["skill_z_score_method"])
    dated_vacancy_signals = [
        signal for signal in regional_signals
        if signal.reporting_period.strip().casefold() not in {"", "unspecified", "demo data"}
    ]
    out_of_region_vacancies = [
        signal for signal in dated_vacancy_signals
        if canonical_nir_geography(signal.province) is None
    ]
    recommendations = []
    for program in programs:
        demand_data = program_demand[program.id]
        demand = demand_data["demand"]
        zscore = calculate_z_score(demand, demand_mean, demand_sd)
        placement = program.employed / program.graduates if program.graduates else 0
        ratio = program.graduates / demand if demand else None
        recommended = recommend_capacity(program.base_capacity, zscore, placement, settings)
        status_text = "Reduce intake" if (ratio is None and program.graduates > 0) or (ratio is not None and ratio > settings["reduce_intake_ratio"]) else "Increase intake" if ratio is not None and ratio < settings["increase_intake_ratio"] else "Maintain"
        recommendations.append({
            "id": program.id, "institutionId": program.institution_id, "name": program.name,
            "category": program.category, "graduates": program.graduates, "employed": program.employed,
            "underemployed": program.underemployed, "enrollment": program.enrollment,
            "baseCapacity": program.base_capacity, "demand": demand,
            "demandSource": demand_data["demandSource"], "demandReportingPeriod": demand_data["reportingPeriod"],
            "regionalDemandMean": round(demand_mean, 2),
            "regionalDemandStdDev": round(demand_sd, 2),
            "placementRate": round(placement * 100, 1), "supplyDemandRatio": round(ratio, 2) if ratio is not None else None,
            "demandZ": round(zscore, 2), "recommendedCapacity": recommended, "status": status_text,
            "skillTags": normalize_skill_tags(program.skill_tags),
            "skillDemandZ": skill_analytics["programScores"][program.id]["skillDemandZ"],
            "matchedSkills": skill_analytics["programScores"][program.id]["matchedSkills"],
        })

    return {
        "region": "Negros Island Region",
        "zScoreAnalytics": {
            "formula": "z = (x - Î¼) / Ïƒ",
            "metric": "Category vacancies in latest available reporting period; manual program demand when no category signal exists",
            "comparisonGroup": "All configured NIR degree programs",
            "populationSize": len(demand_values),
            "mean": round(demand_mean, 2),
            "standardDeviation": round(demand_sd, 2),
            "method": f"{settings['demand_z_score_method'].title()} standard deviation",
            "settings": settings,
        },
        "skillZScoreAnalytics": {key: value for key, value in skill_analytics.items() if key != "programScores"},
        "vacancyDataQuality": {
            "activeRecordCount": len(active_vacancy_signals),
            "datedRecordCount": len(dated_vacancy_signals),
            "outOfRegionRecordCount": len(out_of_region_vacancies),
            "geographies": sorted({canonical_nir_geography(signal.province) for signal in active_vacancy_signals}),
            "categories": sorted({signal.category for signal in active_vacancy_signals}),
            "sources": sorted({signal.source for signal in active_vacancy_signals}),
            "reportingPeriods": sorted({signal.reporting_period for signal in active_vacancy_signals}),
            "skillTaggedRecordCount": sum(bool(normalize_skill_tags(signal.skill_tags)) for signal in active_vacancy_signals),
            "note": "Only dated records with a recognized NIR geography enter vacancy analytics. Coverage counts do not establish source authorization or regional representativeness.",
        },
        "analyticsSettings": settings,
        "institutions": [{"id": item.id, "name": item.name, "province": item.province, "shortName": item.short_name, "campuses": item.campuses.split("|") if item.campuses else []} for item in institutions],
        "graduates": [{"id": item.id, "name": item.name, "institutionId": item.institution_id, "programId": item.program_id, "graduationYear": item.graduation_year, "employed": item.employed, "matched": item.employed and item.matched, "occupation": item.occupation, "skillTags": normalize_skill_tags(item.skill_tags)} for item in graduates],
        "metrics": {
            "institutions": len(institutions), "programs": len(programs),
            "graduatePlacementRate": round(employed / len(graduates) * 100) if graduates else 0,
            "graduateMatchRate": round(matched / employed * 100) if employed else 0,
            "atRiskStudents": sum(student.status != "Healthy" for student in students),
            "openAlerts": sum(not alert.resolved for alert in alerts),
        },
        "recommendations": recommendations,
        # Keep seeded demonstration rows visible in the readiness counter, but
        # out of operational labor tables and dashboard widgets.
        "laborSignals": [{"id": item.id, "occupation": item.occupation, "category": item.category, "vacancies": item.vacancies, "monthlyGrowth": item.monthly_growth, "province": item.province, "source": item.source, "reportingPeriod": item.reporting_period, "sourceUrl": item.source_url, "sourceType": item.source_type, "skillTags": normalize_skill_tags(item.skill_tags)} for item in active_vacancy_signals],
        "alerts": [] if user["role"] == "analyst" else [{"id": item.id, "studentId": item.student_id, "severity": item.severity, "message": item.message, "resolved": item.resolved} for item in alerts],
    }


@app.get("/api/students")
def students(user: dict = Depends(current_user), db: Session = Depends(get_db)):
    require_roles(user, {"admin", "institution"})
    ids = scoped_institution_ids(db, user)
    rows = db.query(Student).filter(Student.institution_id.in_(ids)).all()
    return [{
        "id": row.id, "name": row.name, "institutionId": row.institution_id, "programId": row.program_id,
        "yearLevel": row.year_level, "gpa": row.gpa, "attendance": row.attendance,
        "milestones": row.milestones, "status": row.status,
        "hasContactEmail": bool(row.contact_email_enc), "hasContactPhone": bool(row.contact_phone_enc),
        "notificationConsent": row.notification_consent,
    } for row in rows]


@app.post("/api/students", status_code=201)
def create_student(body: StudentCreate, user: dict = Depends(current_user), db: Session = Depends(get_db)):
    require_roles(user, {"admin", "institution"})
    ensure_user_can_edit_institution(user, body.institution_id)
    if db.query(Student).filter(Student.id == body.id).first():
        raise HTTPException(status_code=409, detail="Student ID already exists")
    validate_program_institution(db, body.program_id, body.institution_id)
    row = Student(**student_values(body))
    db.add(row)
    db.flush()
    created_alert = assess_student_risk(db, row)
    db.commit()
    audit(db, user, "Created student record", row.id)
    deliveries = []
    if created_alert:
        audit(db, user, "Created proactive retention alert", row.id)
        alert = db.query(Alert).filter(Alert.student_id == row.id, Alert.resolved.is_(False)).first()
        if alert:
            deliveries = deliver_notification(db, alert, row)
    return {"id": row.id, "name": row.name, "status": row.status, "alertCreated": created_alert, "notifications": deliveries}


@app.put("/api/students/{student_id}")
def update_student(student_id: str, body: StudentCreate, user: dict = Depends(current_user), db: Session = Depends(get_db)):
    require_roles(user, {"admin", "institution"})
    row = db.query(Student).filter(Student.id == student_id).first()
    if not row:
        raise HTTPException(status_code=404, detail="Student not found")
    if body.id != student_id:
        raise HTTPException(status_code=422, detail="Student ID cannot be changed")
    ensure_user_can_edit_institution(user, row.institution_id)
    ensure_user_can_edit_institution(user, body.institution_id)
    validate_program_institution(db, body.program_id, body.institution_id)
    for key, value in student_values(body).items():
        setattr(row, key, value)
    created_alert = assess_student_risk(db, row)
    db.commit()
    audit(db, user, "Updated student record", student_id)
    deliveries = []
    if created_alert:
        audit(db, user, "Created proactive retention alert", student_id)
        alert = db.query(Alert).filter(Alert.student_id == row.id, Alert.resolved.is_(False)).first()
        if alert:
            deliveries = deliver_notification(db, alert, row)
    return {"id": row.id, "name": row.name, "status": row.status, "alertCreated": created_alert, "notifications": deliveries}


@app.delete("/api/students/{student_id}", status_code=204)
def delete_student(student_id: str, user: dict = Depends(current_user), db: Session = Depends(get_db)):
    require_roles(user, {"admin", "institution"})
    row = db.query(Student).filter(Student.id == student_id).first()
    if not row:
        raise HTTPException(status_code=404, detail="Student not found")
    ensure_user_can_edit_institution(user, row.institution_id)
    if db.query(Alert).filter(Alert.student_id == student_id).first():
        raise HTTPException(status_code=409, detail="Resolve or remove linked alerts before deleting this student")
    db.delete(row)
    db.commit()
    audit(db, user, "Deleted student record", student_id)
    return


@app.get("/api/graduates")
def graduates(user: dict = Depends(current_user), db: Session = Depends(get_db)):
    require_roles(user, {"admin", "analyst", "institution"})
    ids = scoped_institution_ids(db, user)
    rows = db.query(Graduate).filter(Graduate.institution_id.in_(ids)).all()
    return [{"id": row.id, "name": row.name, "institutionId": row.institution_id, "programId": row.program_id, "graduationYear": row.graduation_year, "employed": row.employed, "matched": row.employed and row.matched, "occupation": row.occupation, "skillTags": normalize_skill_tags(row.skill_tags)} for row in rows]


@app.post("/api/graduates", status_code=201)
def create_graduate(body: GraduateCreate, user: dict = Depends(current_user), db: Session = Depends(get_db)):
    require_roles(user, {"admin", "institution"})
    ensure_user_can_edit_institution(user, body.institution_id)
    if db.query(Graduate).filter(Graduate.id == body.id).first():
        raise HTTPException(status_code=409, detail="Graduate ID already exists")
    validate_program_institution(db, body.program_id, body.institution_id)
    row = Graduate(**body.model_dump())
    db.add(row)
    db.commit()
    audit(db, user, "Created graduate tracer record", row.id)
    return {"id": row.id, "name": row.name}


@app.put("/api/graduates/{graduate_id}")
def update_graduate(graduate_id: str, body: GraduateCreate, user: dict = Depends(current_user), db: Session = Depends(get_db)):
    require_roles(user, {"admin", "institution"})
    row = db.query(Graduate).filter(Graduate.id == graduate_id).first()
    if not row:
        raise HTTPException(status_code=404, detail="Graduate not found")
    if body.id != graduate_id:
        raise HTTPException(status_code=422, detail="Graduate ID cannot be changed")
    ensure_user_can_edit_institution(user, row.institution_id)
    ensure_user_can_edit_institution(user, body.institution_id)
    validate_program_institution(db, body.program_id, body.institution_id)
    for key, value in body.model_dump().items():
        setattr(row, key, value)
    db.commit()
    audit(db, user, "Updated graduate tracer record", graduate_id)
    return {"id": row.id, "name": row.name}


@app.delete("/api/graduates/{graduate_id}", status_code=204)
def delete_graduate(graduate_id: str, user: dict = Depends(current_user), db: Session = Depends(get_db)):
    require_roles(user, {"admin", "institution"})
    row = db.query(Graduate).filter(Graduate.id == graduate_id).first()
    if not row:
        raise HTTPException(status_code=404, detail="Graduate not found")
    ensure_user_can_edit_institution(user, row.institution_id)
    db.delete(row)
    db.commit()
    audit(db, user, "Deleted graduate tracer record", graduate_id)
    return


@app.get("/api/tracer/matches")
def tracer_matches(user: dict = Depends(current_user), db: Session = Depends(get_db)):
    require_roles(user, {"admin", "analyst", "institution"})
    institution_ids = scoped_institution_ids(db, user)
    graduates = db.query(Graduate).filter(Graduate.institution_id.in_(institution_ids)).all()
    signals = current_labor_signals(db.query(LaborSignal).all())
    programs = {row.id: row for row in db.query(Program).all()}
    matches = []
    for graduate in graduates:
        graduate_skills = set(normalize_skill_tags(graduate.skill_tags))
        program = programs.get(graduate.program_id)
        if program:
            graduate_skills.update(normalize_skill_tags(program.skill_tags))
        occupation = graduate.occupation.strip().casefold()
        candidates = []
        for signal in signals:
            signal_skills = set(normalize_skill_tags(signal.skill_tags))
            exact_occupation = occupation == signal.occupation.strip().casefold()
            overlap = graduate_skills & signal_skills
            if exact_occupation or overlap:
                candidates.append({
                    "occupation": signal.occupation,
                    "province": signal.province,
                    "vacancies": signal.vacancies,
                    "source": signal.source,
                    "matchType": "occupation" if exact_occupation else "skills",
                    "matchedSkills": sorted(overlap),
                    "reviewRequired": True,
                })
        candidates.sort(key=lambda row: (row["matchType"] != "occupation", -row["vacancies"], row["occupation"].casefold()))
        matches.append({
            "graduateId": graduate.id,
            "graduateName": graduate.name,
            "programId": graduate.program_id,
            "graduateOccupation": graduate.occupation,
            "reportedEmployed": graduate.employed,
            "reportedDegreeMatched": graduate.employed and graduate.matched,
            "candidates": candidates,
        })
    return matches


@app.get("/api/programs")
def list_programs(user: dict = Depends(current_user), db: Session = Depends(get_db)):
    require_roles(user, {"admin", "analyst", "institution"})
    ids = scoped_institution_ids(db, user)
    rows = db.query(Program).filter(Program.institution_id.in_(ids)).all()
    return [{"id": row.id, "institutionId": row.institution_id, "name": row.name, "category": row.category, "graduates": row.graduates, "employed": row.employed, "underemployed": row.underemployed, "enrollment": row.enrollment, "baseCapacity": row.base_capacity, "demand": row.demand, "skillTags": normalize_skill_tags(row.skill_tags)} for row in rows]


@app.post("/api/programs", status_code=201)
def create_program(body: ProgramCreate, user: dict = Depends(current_user), db: Session = Depends(get_db)):
    require_roles(user, {"admin"})
    if not db.query(Institution).filter(Institution.id == body.institution_id).first():
        raise HTTPException(status_code=422, detail="Institution does not exist")
    if db.query(Program).filter(Program.id == body.id).first():
        raise HTTPException(status_code=409, detail="Program ID already exists")
    if body.employed > body.graduates or body.underemployed > body.graduates:
        raise HTTPException(status_code=422, detail="Employment outcome counts cannot exceed total graduates")
    row = Program(**body.model_dump())
    db.add(row)
    db.commit()
    audit(db, user, "Created academic program", row.id)
    return {"id": row.id, "name": row.name}


@app.put("/api/programs/{program_id}")
def update_program(program_id: str, body: ProgramCreate, user: dict = Depends(current_user), db: Session = Depends(get_db)):
    require_roles(user, {"admin"})
    row = db.query(Program).filter(Program.id == program_id).first()
    if not row:
        raise HTTPException(status_code=404, detail="Program not found")
    if body.id != program_id:
        raise HTTPException(status_code=422, detail="Program ID cannot be changed")
    if body.employed > body.graduates or body.underemployed > body.graduates:
        raise HTTPException(status_code=422, detail="Employment outcome counts cannot exceed total graduates")
    if not db.query(Institution).filter(Institution.id == body.institution_id).first():
        raise HTTPException(status_code=422, detail="Institution does not exist")
    if body.institution_id != row.institution_id and (
        db.query(Student).filter(Student.program_id == program_id).first()
        or db.query(Graduate).filter(Graduate.program_id == program_id).first()
    ):
        raise HTTPException(status_code=409, detail="Cannot move a program with linked student or graduate records")
    for key, value in body.model_dump().items():
        setattr(row, key, value)
    db.commit()
    audit(db, user, "Updated academic program", program_id)
    return {"id": row.id, "name": row.name}


@app.delete("/api/programs/{program_id}", status_code=204)
def delete_program(program_id: str, user: dict = Depends(current_user), db: Session = Depends(get_db)):
    require_roles(user, {"admin"})
    row = db.query(Program).filter(Program.id == program_id).first()
    if not row:
        raise HTTPException(status_code=404, detail="Program not found")
    if db.query(Student).filter(Student.program_id == program_id).first() or db.query(Graduate).filter(Graduate.program_id == program_id).first():
        raise HTTPException(status_code=409, detail="Cannot delete a program with student or graduate records")
    if db.query(CapacityPlan).filter(CapacityPlan.program_id == program_id).first():
        raise HTTPException(status_code=409, detail="Cannot delete a program with capacity plans")
    db.delete(row)
    db.commit()
    audit(db, user, "Deleted academic program", program_id)
    return


def capacity_recommendations(db: Session) -> dict[str, tuple[int, str]]:
    programs = db.query(Program).all()
    settings = get_analytics_settings(db)
    demand_by_program = aggregate_program_demand(programs, db.query(LaborSignal).all())
    demand_values = [demand_by_program[program.id]["demand"] for program in programs]
    demand_mean = sum(demand_values) / len(demand_values) if demand_values else 0
    demand_sd = calculate_standard_deviation(demand_values, settings["demand_z_score_method"])
    plans = {}
    for program in programs:
        demand_data = demand_by_program[program.id]
        demand = demand_data["demand"]
        zscore = calculate_z_score(demand, demand_mean, demand_sd)
        placement = program.employed / program.graduates if program.graduates else 0
        recommended = recommend_capacity(program.base_capacity, zscore, placement, settings)
        ratio = program.graduates / demand if demand else None
        action = "Reduce intake" if (ratio is None and program.graduates > 0) or (ratio is not None and ratio > settings["reduce_intake_ratio"]) else "Increase intake" if ratio is not None and ratio < settings["increase_intake_ratio"] else "Maintain"
        ratio_label = f"{ratio:.2f}" if ratio is not None else "undefined (zero demand)"
        rationale = (
            f"Demand input {demand} ({demand_data['demandSource']}; "
            f"reporting period {demand_data['reportingPeriod'] or 'not applicable'}); "
            f"regional demand Z-score {zscore:.2f} using {settings['demand_z_score_method']} standard deviation; "
            f"graduate employment rate {placement * 100:.1f}%; supply-to-demand ratio {ratio_label}. "
            f"Capacity = base × (1 + clamp({settings['capacity_demand_weight']} × demand Z, "
            f"{settings['capacity_min_adjustment']}, {settings['capacity_max_adjustment']})) "
            f"× (1 - {settings['placement_weight']} + {settings['placement_weight']} × "
            f"clamp(placement rate, {settings['placement_rate_floor']}, {settings['placement_rate_ceiling']})); rounded to an integer. "
            f"Intake action thresholds: increase below {settings['increase_intake_ratio']}; "
            f"reduce above {settings['reduce_intake_ratio']}. Validate policy with CHED/NIR stakeholders before adoption."
        )
        plans[program.id] = (recommended, rationale)
    return plans


@app.get("/api/analytics/settings")
def read_analytics_settings(user: dict = Depends(current_user), db: Session = Depends(get_db)):
    require_roles(user, {"admin", "analyst", "institution"})
    return get_analytics_settings(db)


@app.patch("/api/analytics/settings")
def update_analytics_settings(body: AnalyticsSettingsUpdate, user: dict = Depends(current_user), db: Session = Depends(get_db)):
    require_roles(user, {"admin"})
    settings = body.model_dump()
    for key, value in settings.items():
        db_key = f"analytics.{key}"
        row = db.query(SystemSetting).filter(SystemSetting.key == db_key).first()
        if row:
            row.value = str(value)
        else:
            db.add(SystemSetting(key=db_key, value=str(value)))
    db.commit()
    audit(db, user, "Updated analytics policy settings", json.dumps(settings, sort_keys=True))
    return settings


@app.get("/api/capacity/plans")
def list_capacity_plans(user: dict = Depends(current_user), db: Session = Depends(get_db)):
    require_roles(user, {"admin", "analyst", "institution"})
    institution_ids = scoped_institution_ids(db, user)
    rows = (
        db.query(CapacityPlan, Program)
        .join(Program, CapacityPlan.program_id == Program.id)
        .filter(Program.institution_id.in_(institution_ids))
        .order_by(CapacityPlan.academic_year.desc(), CapacityPlan.term, Program.name)
        .all()
    )
    return [{
        "id": plan.id,
        "programId": program.id,
        "programName": program.name,
        "institutionId": program.institution_id,
        "academicYear": plan.academic_year,
        "term": plan.term,
        "proposedCapacity": plan.proposed_capacity,
        "approvedCapacity": plan.approved_capacity,
        "status": plan.status,
        "rationale": plan.rationale,
    } for plan, program in rows]


@app.post("/api/capacity/plans/generate")
def generate_capacity_plans(body: CapacityPlanGenerate, user: dict = Depends(current_user), db: Session = Depends(get_db)):
    require_roles(user, {"admin"})
    generated = capacity_recommendations(db)
    created = 0
    updated = 0
    for program_id, (recommended, rationale) in generated.items():
        existing = db.query(CapacityPlan).filter(
            CapacityPlan.program_id == program_id,
            CapacityPlan.academic_year == body.academic_year,
            CapacityPlan.term == body.term,
        ).first()
        if existing and existing.status == "Approved":
            continue
        if existing:
            existing.proposed_capacity = recommended
            existing.rationale = rationale
            updated += 1
        else:
            db.add(CapacityPlan(
                id=f"cap-{uuid.uuid4().hex}",
                program_id=program_id,
                academic_year=body.academic_year,
                term=body.term,
                proposed_capacity=recommended,
                status="Proposed",
                rationale=rationale,
                created_by=user["id"],
            ))
            created += 1
    db.commit()
    audit(db, user, "Generated academic-term capacity plan", f"{body.academic_year} {body.term}: {created} created, {updated} refreshed")
    return {"created": created, "updated": updated, "plans": list_capacity_plans(user, db)}


@app.patch("/api/capacity/plans/{plan_id}")
def approve_capacity_plan(plan_id: str, body: CapacityPlanApproval, user: dict = Depends(current_user), db: Session = Depends(get_db)):
    require_roles(user, {"admin"})
    row = db.query(CapacityPlan).filter(CapacityPlan.id == plan_id).first()
    if not row:
        raise HTTPException(status_code=404, detail="Capacity plan not found")
    row.approved_capacity = body.approved_capacity
    row.status = "Approved"
    db.commit()
    audit(db, user, "Approved academic-term capacity", f"{row.program_id}: {row.academic_year} {row.term} = {row.approved_capacity}")
    return {"id": row.id, "approvedCapacity": row.approved_capacity, "status": row.status}


@app.post("/api/institutions", status_code=201)
def create_institution(body: InstitutionCreate, user: dict = Depends(current_user), db: Session = Depends(get_db)):
    require_roles(user, {"admin"})
    if db.query(Institution).filter(Institution.id == body.id).first():
        raise HTTPException(status_code=409, detail="Institution ID already exists")
    row = Institution(id=body.id, name=body.name, province=body.province, short_name=body.short_name, campuses="|".join(body.campuses))
    db.add(row)
    db.commit()
    audit(db, user, "Created institution", row.id)
    return {"id": row.id, "name": row.name}


@app.put("/api/institutions/{institution_id}")
def update_institution(institution_id: str, body: InstitutionCreate, user: dict = Depends(current_user), db: Session = Depends(get_db)):
    require_roles(user, {"admin"})
    row = db.query(Institution).filter(Institution.id == institution_id).first()
    if not row:
        raise HTTPException(status_code=404, detail="Institution not found")
    if body.id != institution_id:
        raise HTTPException(status_code=422, detail="Institution ID cannot be changed")
    row.id = body.id
    row.name = body.name
    row.province = body.province
    row.short_name = body.short_name
    row.campuses = "|".join(body.campuses)
    db.commit()
    audit(db, user, "Updated institution", institution_id)
    return {"id": row.id, "name": row.name}


@app.delete("/api/institutions/{institution_id}", status_code=204)
def delete_institution(institution_id: str, user: dict = Depends(current_user), db: Session = Depends(get_db)):
    require_roles(user, {"admin"})
    row = db.query(Institution).filter(Institution.id == institution_id).first()
    if not row:
        raise HTTPException(status_code=404, detail="Institution not found")
    if db.query(Program).filter(Program.institution_id == institution_id).first():
        raise HTTPException(status_code=409, detail="Cannot delete an institution with program records")
    if db.query(User).filter(User.institution_id == institution_id).first():
        raise HTTPException(status_code=409, detail="Cannot delete an institution with assigned user accounts")
    db.delete(row)
    db.commit()
    audit(db, user, "Deleted institution", institution_id)
    return


@app.post("/api/labor-signals")
def add_labor_signal(body: LaborSignalCreate, user: dict = Depends(current_user), db: Session = Depends(get_db)):
    require_roles(user, {"admin", "analyst"})
    row = LaborSignal(**body.model_dump(), source_type="manual")
    db.add(row)
    db.commit()
    audit(db, user, "Added labor signal", body.occupation)
    db.refresh(row)
    return {"id": row.id, "occupation": row.occupation, "category": row.category, "vacancies": row.vacancies, "monthlyGrowth": row.monthly_growth, "province": row.province, "source": row.source, "reportingPeriod": row.reporting_period, "sourceUrl": row.source_url, "sourceType": row.source_type, "skillTags": normalize_skill_tags(row.skill_tags)}


@app.get("/api/employment-indicators")
def list_employment_indicators(user: dict = Depends(current_user), db: Session = Depends(get_db)):
    require_roles(user, {"admin", "analyst", "institution"})
    rows = db.query(EmploymentIndicator).order_by(EmploymentIndicator.year.desc(), EmploymentIndicator.geography, EmploymentIndicator.occupation_group).all()
    return [{"id": row.id, "geography": row.geography, "occupationGroup": row.occupation_group, "year": row.year, "employedPersons": row.employed_persons, "source": row.source, "sourceUrl": row.source_url, "unit": row.unit} for row in rows]


@app.post("/api/alerts/run")
def run_retention_scan(user: dict = Depends(current_user), db: Session = Depends(get_db)):
    require_roles(user, {"admin", "institution"})
    created = 0
    student_query = db.query(Student)
    if user["role"] == "institution":
        student_query = student_query.filter(Student.institution_id == user["institution_id"])
    at_risk_students = []
    for student in student_query.all():
        if assess_student_risk(db, student):
            created += 1
            at_risk_students.append(student)
    db.commit()
    deliveries = []
    for student in at_risk_students:
        alert = db.query(Alert).filter(Alert.student_id == student.id, Alert.resolved.is_(False)).first()
        if alert:
            deliveries.extend(deliver_notification(db, alert, student))
    audit(db, user, "Ran retention scan", f"{created} new alerts")
    return {"created": created, "notifications": deliveries, "message": f"Retention scan complete. {created} new alert(s) created."}


@app.post("/api/alerts")
def add_alert(body: AlertCreate, user: dict = Depends(current_user), db: Session = Depends(get_db)):
    require_roles(user, {"admin", "institution"})
    student = db.query(Student).filter(Student.id == body.student_id).first()
    if not student:
        raise HTTPException(status_code=404, detail="Student not found")
    ensure_user_can_edit_institution(user, student.institution_id)
    alert_id = f"a-{db.query(func.count(Alert.id)).scalar() + 1}"
    row = Alert(id=alert_id, student_id=body.student_id, severity=body.severity, message=body.message, resolved=False)
    db.add(row)
    db.commit()
    audit(db, user, "Created retention alert", body.student_id)
    notifications = deliver_notification(db, row, student)
    return {"id": row.id, "studentId": row.student_id, "severity": row.severity, "message": row.message, "resolved": row.resolved, "notifications": notifications}


@app.get("/api/interventions")
def list_interventions(user: dict = Depends(current_user), db: Session = Depends(get_db)):
    require_roles(user, {"admin", "institution"})
    institution_ids = scoped_institution_ids(db, user)
    rows = (
        db.query(Intervention, Student, User)
        .join(Student, Intervention.student_id == Student.id)
        .outerjoin(User, Intervention.created_by == User.id)
        .filter(Student.institution_id.in_(institution_ids))
        .order_by(Intervention.created_at.desc())
        .all()
    )
    return [{
        "id": intervention.id,
        "studentId": student.id,
        "studentName": student.name,
        "institutionId": student.institution_id,
        "alertId": intervention.alert_id,
        "type": intervention.intervention_type,
        "notes": intervention.notes,
        "status": intervention.status,
        "followUpDate": intervention.follow_up_date.isoformat() if intervention.follow_up_date else None,
        "createdAt": (intervention.created_at.replace(tzinfo=timezone.utc) if intervention.created_at.tzinfo is None else intervention.created_at).isoformat(),
        "createdBy": actor.name if actor else "Former user",
    } for intervention, student, actor in rows]


@app.post("/api/interventions", status_code=201)
def create_intervention(body: InterventionCreate, user: dict = Depends(current_user), db: Session = Depends(get_db)):
    require_roles(user, {"admin", "institution"})
    student = db.query(Student).filter(Student.id == body.student_id).first()
    if not student:
        raise HTTPException(status_code=404, detail="Student not found")
    ensure_user_can_edit_institution(user, student.institution_id)
    if body.alert_id:
        alert = db.query(Alert).filter(Alert.id == body.alert_id, Alert.student_id == student.id).first()
        if not alert:
            raise HTTPException(status_code=422, detail="Alert must belong to the selected student")
    else:
        open_alerts = db.query(Alert).filter(Alert.student_id == student.id, Alert.resolved.is_(False)).all()
        if len(open_alerts) == 1:
            body.alert_id = open_alerts[0].id
    row = Intervention(
        id=f"intervention-{uuid.uuid4().hex}",
        student_id=student.id,
        alert_id=body.alert_id,
        intervention_type=body.intervention_type,
        notes=body.notes,
        status=body.status,
        follow_up_date=body.follow_up_date,
        created_by=user["id"],
    )
    db.add(row)
    db.commit()
    audit(db, user, "Recorded student intervention", f"{student.id}: {body.intervention_type} ({body.status})")
    db.refresh(row)
    return {"id": row.id, "studentId": student.id, "type": row.intervention_type, "status": row.status}


@app.patch("/api/interventions/{intervention_id}")
def update_intervention(intervention_id: str, body: InterventionUpdate, user: dict = Depends(current_user), db: Session = Depends(get_db)):
    require_roles(user, {"admin", "institution"})
    row = db.query(Intervention).filter(Intervention.id == intervention_id).first()
    if not row:
        raise HTTPException(status_code=404, detail="Intervention not found")
    student = db.query(Student).filter(Student.id == row.student_id).first()
    if not student:
        raise HTTPException(status_code=404, detail="Intervention student not found")
    ensure_user_can_edit_institution(user, student.institution_id)
    updates = body.model_dump(exclude_unset=True)
    if not updates:
        raise HTTPException(status_code=422, detail="Provide at least one intervention field to update")
    for field, value in updates.items():
        if value is None and field != "follow_up_date":
            raise HTTPException(status_code=422, detail=f"{field} cannot be null")
        setattr(row, field, value)
    db.commit()
    audit(db, user, "Updated student intervention", f"{student.id}: {row.intervention_type} ({row.status})")
    return {"id": row.id, "status": row.status, "followUpDate": row.follow_up_date.isoformat() if row.follow_up_date else None}


@app.patch("/api/programs/{program_id}/skills")
def update_program_skills(program_id: str, body: SkillTagsUpdate, user: dict = Depends(current_user), db: Session = Depends(get_db)):
    require_roles(user, {"admin"})
    row = db.query(Program).filter(Program.id == program_id).first()
    if not row:
        raise HTTPException(status_code=404, detail="Program not found")
    row.skill_tags = body.skill_tags
    db.commit()
    audit(db, user, "Updated program skill tags", program_id)
    return {"id": row.id, "skillTags": normalize_skill_tags(row.skill_tags)}


@app.get("/api/notifications")
def list_notifications(user: dict = Depends(current_user), db: Session = Depends(get_db)):
    require_roles(user, {"admin", "institution"})
    institution_ids = scoped_institution_ids(db, user)
    rows = (
        db.query(NotificationDelivery)
        .join(Student, NotificationDelivery.student_id == Student.id)
        .filter(Student.institution_id.in_(institution_ids))
        .order_by(NotificationDelivery.created_at.desc())
        .all()
    )
    return [{
        "id": row.id,
        "studentId": row.student_id,
        "channel": row.channel,
        "status": row.status,
        "result": row.result,
        "attemptCount": row.attempt_count,
        "createdAt": (row.created_at.replace(tzinfo=timezone.utc) if row.created_at.tzinfo is None else row.created_at).isoformat(),
    } for row in rows]


@app.post("/api/notifications/retry")
def retry_notifications(user: dict = Depends(current_user), db: Session = Depends(get_db)):
    require_roles(user, {"admin"})
    rows = db.query(NotificationDelivery).filter(NotificationDelivery.status.in_(("Pending", "Failed"))).all()
    outcomes = []
    for delivery in rows:
        alert = db.query(Alert).filter(Alert.id == delivery.alert_id).first()
        student = db.query(Student).filter(Student.id == delivery.student_id).first()
        if not alert or not student or not student.notification_consent:
            delivery.status = "Suppressed"
            delivery.result = "Alert, student, or active consent is unavailable"
            db.commit()
            outcomes.append({"id": delivery.id, "status": delivery.status})
            continue
        outcomes.extend(deliver_notification(db, alert, student))
    audit(db, user, "Retried notification deliveries", f"{len(outcomes)} channel outcome(s)")
    return {"results": outcomes}


@app.patch("/api/alerts/{alert_id}")
def resolve_alert(alert_id: str, payload: dict, user: dict = Depends(current_user), db: Session = Depends(get_db)):
    require_roles(user, {"admin", "institution"})
    row = db.query(Alert).filter(Alert.id == alert_id).first()
    if not row:
        raise HTTPException(status_code=404, detail="Alert not found")
    student = db.query(Student).filter(Student.id == row.student_id).first()
    if not student:
        raise HTTPException(status_code=404, detail="Alert student not found")
    ensure_user_can_edit_institution(user, student.institution_id)
    if not isinstance(payload.get("resolved"), bool):
        raise HTTPException(status_code=422, detail="resolved must be a boolean")
    row.resolved = payload["resolved"]
    db.commit()
    audit(db, user, "Updated retention alert", alert_id)
    return {"id": row.id, "resolved": row.resolved}


@app.get("/api/audit")
def audit_log(user: dict = Depends(current_user), db: Session = Depends(get_db)):
    require_roles(user, {"admin"})
    return [{"id": row.id, "actor": row.actor, "role": row.role, "action": row.action, "details": row.details} for row in db.query(Audit).order_by(Audit.id.desc()).all()]


@app.get("/api/operations")
def operations(user: dict = Depends(current_user), db: Session = Depends(get_db)):
    require_roles(user, {"admin", "analyst", "institution"})
    ids = scoped_institution_ids(db, user)
    institutions = db.query(Institution).filter(Institution.id.in_(ids)).all()
    configured_integrations = [
        ("DOLE Labor Market Feed", "DOLE_FEED_URL", "DOLE_FEED_API_KEY"),
        ("PESO Employment Registry", "PESO_FEED_URL", "PESO_FEED_API_KEY"),
        ("DepEd Demand Registry", "DEPED_FEED_URL", "DEPED_FEED_API_KEY"),
        ("PhilJobNet Vacancies", "PHILJOBNET_FEED_URL", "PHILJOBNET_FEED_API_KEY"),
        ("Industry Vacancy Registry", "INDUSTRY_FEED_URL", "INDUSTRY_FEED_API_KEY"),
    ]
    saved_sync_settings = {
        row.key.removeprefix("integration."): row.value
        for row in db.query(SystemSetting).filter(SystemSetting.key.like("integration.%")).all()
    }
    integrations = []
    for name, url_key, key_key in configured_integrations:
        provider = url_key.removesuffix("_FEED_URL").casefold()
        secure_endpoint = is_secure_feed_endpoint(os.getenv(url_key, ""))
        last_sync = saved_sync_settings.get(f"{provider}.last_success_at")
        integrations.append({
            "name": name,
            "status": f"Last successful sync: {last_sync}" if last_sync else "Endpoint configured; sync test required" if secure_endpoint else "Missing authorized HTTPS endpoint",
            "mode": "Authenticated JSON API",
            "configured": secure_endpoint,
            "credentialConfigured": bool(os.getenv(key_key)),
            "lastSyncedAt": last_sync,
            "lastSyncRecords": saved_sync_settings.get(f"{provider}.last_record_count"),
        })
    regional_programs = db.query(Program).filter(Program.institution_id.in_(ids)).all()
    labor_signals = db.query(LaborSignal).all()
    programs_with_skills = sum(bool(normalize_skill_tags(program.skill_tags)) for program in regional_programs)
    dated_labor_signals = sum(
        signal.reporting_period.strip().casefold() not in {"", "unspecified", "demo data"}
        for signal in labor_signals
    )
    demo_labor_signals = sum(signal.source_type == "demo" for signal in labor_signals)
    institutions_with_programs = {
        program.institution_id for program in regional_programs
    }
    integrations.append({"name": "HEI Registrar Records", "status": "Database records active", "mode": "API / CSV import", "configured": True, "credentialConfigured": None, "lastSyncedAt": None, "lastSyncRecords": None})
    return {
        "institutions": [{"id": row.id, "name": row.name, "province": row.province, "shortName": row.short_name, "campuses": row.campuses.split("|") if row.campuses else []} for row in institutions],
        "integrations": integrations,
        "dataReadiness": {
            "institutionCount": len(institutions),
            "institutionsWithPrograms": len(institutions_with_programs),
            "programCount": len(regional_programs),
            "programsWithSkillTags": programs_with_skills,
            "laborSignalCount": len(labor_signals),
            "datedLaborSignalCount": dated_labor_signals,
            "demoLaborSignalCount": demo_labor_signals,
            "note": "Counts describe records currently loaded; they do not confirm regional completeness, source authorization, or data quality.",
        },
        "compliance": {
            setting.key.removeprefix("compliance.").replace("_", " ").title(): setting.value
            for setting in db.query(SystemSetting).filter(SystemSetting.key.like("compliance.%")).all()
        },
        "dataCounts": {
            "students": db.query(func.count(Student.id)).filter(Student.institution_id.in_(ids)).scalar() or 0,
            "graduates": db.query(func.count(Graduate.id)).filter(Graduate.institution_id.in_(ids)).scalar() or 0,
            "programs": db.query(func.count(Program.id)).filter(Program.institution_id.in_(ids)).scalar() or 0,
        },
    }


def project_deliverable_payload(row: ProjectDeliverable) -> dict:
    return {
        "id": row.id,
        "category": row.category,
        "title": row.title,
        "description": row.description,
        "ownerRole": row.owner_role,
        "targetDate": row.target_date.isoformat() if row.target_date else None,
        "status": row.status,
        "evidenceReference": row.evidence_reference,
        "notes": row.notes,
        "updatedAt": row.updated_at.isoformat(),
        "updatedBy": row.updated_by,
    }


@app.get("/api/project-deliverables")
def list_project_deliverables(user: dict = Depends(current_user), db: Session = Depends(get_db)):
    require_roles(user, {"admin", "analyst", "institution"})
    rows = db.query(ProjectDeliverable).order_by(ProjectDeliverable.category, ProjectDeliverable.title).all()
    return [project_deliverable_payload(row) for row in rows]


@app.post("/api/project-deliverables", status_code=201)
def create_project_deliverable(
    body: ProjectDeliverableCreate,
    user: dict = Depends(current_user),
    db: Session = Depends(get_db),
):
    require_roles(user, {"admin"})
    if body.status in {"Submitted", "Verified"} and not body.evidence_reference.strip():
        raise HTTPException(status_code=422, detail="Submitted or verified deliverables require an evidence reference")
    actor = db.query(User).filter(User.id == user["id"]).first()
    row = ProjectDeliverable(
        id=f"deliverable-{uuid.uuid4().hex}",
        **body.model_dump(),
        updated_by=actor.name if actor else "Administrator",
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    audit(db, user, "Created project deliverable", row.title)
    return project_deliverable_payload(row)


@app.patch("/api/project-deliverables/{deliverable_id}")
def update_project_deliverable(
    deliverable_id: str,
    body: ProjectDeliverableUpdate,
    user: dict = Depends(current_user),
    db: Session = Depends(get_db),
):
    require_roles(user, {"admin"})
    row = db.query(ProjectDeliverable).filter(ProjectDeliverable.id == deliverable_id).first()
    if not row:
        raise HTTPException(status_code=404, detail="Project deliverable not found")

    updates = body.model_dump(exclude_unset=True)
    for field in ("category", "title", "description", "owner_role"):
        if field in updates and updates[field] is None:
            raise HTTPException(status_code=422, detail=f"{field} cannot be null")
    if "status" in updates and updates["status"] is None:
        raise HTTPException(status_code=422, detail="status cannot be null")
    resulting_status = updates.get("status", row.status)
    resulting_evidence = updates.get("evidence_reference", row.evidence_reference)
    if resulting_status in {"Submitted", "Verified"} and not (resulting_evidence or "").strip():
        raise HTTPException(status_code=422, detail="Submitted or verified deliverables require an evidence reference")

    for field, value in updates.items():
        if field in {"evidence_reference", "notes"}:
            value = value or ""
        setattr(row, field, value)
    actor = db.query(User).filter(User.id == user["id"]).first()
    row.updated_by = actor.name if actor else "Administrator"
    row.updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(row)
    audit(db, user, "Updated project deliverable", f"{row.title}: {row.status}")
    return project_deliverable_payload(row)


@app.patch("/api/compliance")
def update_compliance(payload: dict, user: dict = Depends(current_user), db: Session = Depends(get_db)):
    require_roles(user, {"admin"})
    allowed = {"Pending", "In progress", "Approved", "Prepared", "Draft"}
    for label, value in payload.items():
        key = "compliance." + label.strip().lower().replace(" ", "_")
        if not isinstance(value, str) or value not in allowed:
            raise HTTPException(status_code=422, detail=f"Invalid compliance status for {label}")
        setting = db.query(SystemSetting).filter(SystemSetting.key == key).first()
        if not setting:
            raise HTTPException(status_code=404, detail=f"Unknown compliance item: {label}")
        setting.value = value
    db.commit()
    audit(db, user, "Updated compliance checklist", json.dumps(payload))
    return {"updated": payload}


@app.post("/api/integrations/sync/{provider}")
def sync_labor_feed(provider: str, user: dict = Depends(current_user), db: Session = Depends(get_db)):
    require_roles(user, {"admin", "analyst"})
    settings = {
        "dole": ("DOLE_FEED_URL", "DOLE_FEED_API_KEY", "DOLE"),
        "peso": ("PESO_FEED_URL", "PESO_FEED_API_KEY", "PESO"),
        "deped": ("DEPED_FEED_URL", "DEPED_FEED_API_KEY", "DepEd"),
        "philjobnet": ("PHILJOBNET_FEED_URL", "PHILJOBNET_FEED_API_KEY", "PhilJobNet"),
        "industry": ("INDUSTRY_FEED_URL", "INDUSTRY_FEED_API_KEY", "Industry Registry"),
    }
    if provider.lower() not in settings:
        raise HTTPException(status_code=404, detail="Unknown feed provider")
    url_key, key_key, source_name = settings[provider.lower()]
    feed_url = os.getenv(url_key)
    if not feed_url:
        raise HTTPException(status_code=409, detail=f"{source_name} feed URL is not configured; obtain authorization and set {url_key}")
    if not is_secure_feed_endpoint(feed_url):
        raise HTTPException(status_code=409, detail=f"{source_name} feed must use an HTTPS URL with a valid host")
    request = urllib.request.Request(feed_url, headers={"Accept": "application/json"})
    api_key = os.getenv(key_key)
    if api_key:
        request.add_header("Authorization", f"Bearer {api_key}")
    try:
        with urllib.request.urlopen(request, timeout=15) as response:
            if response.status != 200:
                raise HTTPException(status_code=502, detail=f"{source_name} returned HTTP {response.status}")
            response_body = response.read(5_000_001)
            if len(response_body) > 5_000_000:
                raise HTTPException(status_code=502, detail=f"{source_name} response exceeds the 5 MB import limit")
            payload = json.loads(response_body.decode("utf-8"))
    except urllib.error.HTTPError as exc:
        raise HTTPException(status_code=502, detail=f"{source_name} rejected the feed request (HTTP {exc.code})") from exc
    except (urllib.error.URLError, TimeoutError) as exc:
        raise HTTPException(status_code=502, detail=f"Could not reach {source_name} feed") from exc
    except json.JSONDecodeError as exc:
        raise HTTPException(status_code=502, detail=f"{source_name} did not return valid JSON") from exc

    is_philjobnet = provider.lower() == "philjobnet"
    snapshot_period = None
    snapshot_source = source_name
    if is_philjobnet:
        if not isinstance(payload, dict) or payload.get("complete_snapshot") is not True:
            raise HTTPException(status_code=422, detail="PhilJobNet must return an explicitly complete snapshot object; partial listing feeds are not imported")
        snapshot_period = payload.get("reporting_period")
        if not isinstance(snapshot_period, str) or not re.fullmatch(r"\d{4}-(?:0[1-9]|1[0-2]|Q[1-4])", snapshot_period.strip(), re.IGNORECASE):
            raise HTTPException(status_code=422, detail="PhilJobNet snapshot must identify one reporting_period in YYYY-MM or YYYY-Qn format")
        snapshot_period = re.sub(r"q", "Q", snapshot_period.strip(), flags=re.IGNORECASE)
        snapshot_source = payload.get("source", source_name)
        if not isinstance(snapshot_source, str) or not snapshot_source.strip():
            raise HTTPException(status_code=422, detail="PhilJobNet snapshot source must be a non-empty string")
        snapshot_source = snapshot_source.strip()
        records = payload.get("data")
    else:
        records = payload.get("data", payload) if isinstance(payload, dict) else payload
    if not isinstance(records, list):
        raise HTTPException(status_code=422, detail="Feed response must be a JSON list or an object containing a data list")
    normalized = []
    seen_keys = set()
    for index, item in enumerate(records):
        if not isinstance(item, dict):
            raise HTTPException(status_code=422, detail=f"Feed record {index + 1} is not an object")
        try:
            tags = item.get("skill_tags", item.get("skills", ""))
            if isinstance(tags, list):
                tags = ", ".join(str(tag) for tag in tags)
            reporting_period = item.get("reporting_period", item.get("reportingPeriod", snapshot_period or ""))
            if not isinstance(reporting_period, str) or reporting_period.strip().casefold() in {"", "unspecified", "demo data"}:
                raise HTTPException(status_code=422, detail=f"Feed record {index + 1} must include a dated reporting_period")
            if is_philjobnet and reporting_period.strip() != snapshot_period:
                raise HTTPException(status_code=422, detail=f"PhilJobNet record {index + 1} does not match the snapshot reporting period")
            record_source = item.get("source") or snapshot_source
            if is_philjobnet and record_source != snapshot_source:
                raise HTTPException(status_code=422, detail=f"PhilJobNet record {index + 1} source differs from the snapshot source")
            validated = LaborSignalCreate.model_validate({
                "occupation": item["occupation"],
                "category": item["category"],
                "vacancies": item["vacancies"],
                "monthly_growth": item.get("monthly_growth", item.get("monthlyGrowth", 0)),
                "province": item["province"],
                "source": record_source if is_philjobnet else (item.get("source") or source_name),
                "reporting_period": reporting_period,
                "source_url": item.get("source_url", item.get("sourceUrl", "")),
                "skill_tags": tags,
            })
            key = (validated.source.casefold(), validated.occupation.casefold(), validated.province.casefold(), validated.category.casefold())
            if key in seen_keys:
                raise HTTPException(status_code=422, detail=f"Feed contains duplicate record key at row {index + 1}")
            seen_keys.add(key)
            normalized.append(validated)
        except (KeyError, TypeError, ValueError, ValidationError) as exc:
            if isinstance(exc, HTTPException):
                raise
            raise HTTPException(status_code=422, detail=f"Feed record {index + 1} is missing valid occupation/category/vacancies/province fields") from exc
    removed = 0
    if is_philjobnet:
        incoming_keys = {
            (item.occupation.casefold(), item.province.casefold(), item.category.casefold())
            for item in normalized
        }
        prior_feed_rows = db.query(LaborSignal).filter(
            func.lower(LaborSignal.source) == snapshot_source.casefold(),
            LaborSignal.source_type == "feed",
        ).all()
        for prior in prior_feed_rows:
            key = (prior.occupation.casefold(), prior.province.casefold(), prior.category.casefold())
            if key not in incoming_keys:
                db.delete(prior)
                removed += 1
    updated = 0
    for item in normalized:
        existing = db.query(LaborSignal).filter(
            func.lower(LaborSignal.source) == item.source.casefold(),
            func.lower(LaborSignal.occupation) == item.occupation.casefold(),
            func.lower(LaborSignal.province) == item.province.casefold(),
            func.lower(LaborSignal.category) == item.category.casefold(),
        ).first()
        if existing:
            existing.vacancies = item.vacancies
            existing.monthly_growth = item.monthly_growth
            existing.skill_tags = item.skill_tags
            existing.reporting_period = item.reporting_period
            existing.source_url = item.source_url
            existing.source_type = "feed"
            updated += 1
        else:
            db.add(LaborSignal(**item.model_dump(), source_type="feed"))
    inserted = len(normalized) - updated
    sync_at = datetime.now(timezone.utc).isoformat()
    for key, value in {
        f"integration.{provider.lower()}.last_success_at": sync_at,
        f"integration.{provider.lower()}.last_record_count": str(len(normalized)),
    }.items():
        setting = db.query(SystemSetting).filter(SystemSetting.key == key).first()
        if setting:
            setting.value = value
        else:
            db.add(SystemSetting(key=key, value=value))
    db.commit()
    audit(db, user, "Synchronized labor feed", f"{source_name}: {len(normalized)} records, {updated} updated, {removed} stale rows removed")
    return {"provider": source_name, "imported": inserted, "updated": updated, "removed": removed, "syncedAt": sync_at}


def import_labor_signals_csv(content: str, user: dict, db: Session):
    if len(content.encode("utf-8")) > 5_000_000:
        raise HTTPException(status_code=413, detail="CSV import is limited to 5 MB")
    reader = csv.DictReader(io.StringIO(content.lstrip("\ufeff"), newline=""))
    headers = reader.fieldnames or []
    normalized_headers = [header.strip().casefold() if isinstance(header, str) else "" for header in headers]
    if not normalized_headers or any(not header for header in normalized_headers):
        raise HTTPException(status_code=422, detail="CSV must include a header row")
    if len(normalized_headers) != len(set(normalized_headers)):
        raise HTTPException(status_code=422, detail="CSV contains duplicate column names")
    reader.fieldnames = normalized_headers
    required_headers = {"occupation", "category", "vacancies", "province", "source", "reporting_period"}
    allowed_headers = required_headers | {"monthly_growth", "skill_tags", "source_url"}
    missing_headers = required_headers - set(normalized_headers)
    if missing_headers:
        raise HTTPException(status_code=422, detail=f"CSV is missing required columns: {', '.join(sorted(missing_headers))}")
    extra_headers = set(normalized_headers) - allowed_headers
    if extra_headers:
        raise HTTPException(status_code=422, detail=f"Unsupported CSV columns: {', '.join(sorted(extra_headers))}. Only aggregated labor-signal fields are accepted.")

    records = list(reader)
    if not records:
        raise HTTPException(status_code=422, detail="CSV has no data rows")
    normalized = []
    seen_keys = set()
    for index, record in enumerate(records, start=2):
        if None in record:
            raise HTTPException(status_code=422, detail=f"CSV row {index} has more values than the header")
        for optional_field in ("monthly_growth", "skill_tags", "source_url"):
            if not record.get(optional_field):
                record.pop(optional_field, None)
        try:
            item = LaborSignalCreate.model_validate(record)
        except ValidationError as exc:
            fields = ", ".join(
                f"{'.'.join(str(part) for part in error['loc'])}: {error['msg']}"
                for error in exc.errors()
            )
            raise HTTPException(status_code=422, detail=f"Labor-signal CSV row {index} is invalid: {fields}") from exc
        key = (
            item.source.casefold(),
            item.occupation.casefold(),
            item.province.casefold(),
            item.category.casefold(),
        )
        if key in seen_keys:
            raise HTTPException(status_code=422, detail=f"CSV contains a duplicate signal key at row {index}")
        seen_keys.add(key)
        normalized.append(item)
    sources = {item.source.casefold() for item in normalized}
    periods = {item.reporting_period.casefold() for item in normalized}
    if len(sources) != 1 or len(periods) != 1:
        raise HTTPException(status_code=422, detail="Each CSV must contain one source and one reporting period; upload separate snapshots for other sources or periods")

    inserted = 0
    updated = 0
    imported_keys = set()
    for item in normalized:
        key = (item.source.casefold(), item.occupation.casefold(), item.province.casefold(), item.category.casefold())
        imported_keys.add(key)
        existing = db.query(LaborSignal).filter(
            func.lower(LaborSignal.source) == item.source.casefold(),
            func.lower(LaborSignal.occupation) == item.occupation.casefold(),
            func.lower(LaborSignal.province) == item.province.casefold(),
            func.lower(LaborSignal.category) == item.category.casefold(),
        ).first()
        values = item.model_dump()
        if existing:
            for field, value in values.items():
                setattr(existing, field, value)
            existing.source_type = "uploaded"
            updated += 1
        else:
            db.add(LaborSignal(**values, source_type="uploaded"))
            inserted += 1
    removed = 0
    for existing in db.query(LaborSignal).filter(
        func.lower(LaborSignal.source) == normalized[0].source.casefold(),
        LaborSignal.source_type == "uploaded",
    ).all():
        existing_key = (
            existing.source.casefold(),
            existing.occupation.casefold(),
            existing.province.casefold(),
            existing.category.casefold(),
        )
        if existing_key not in imported_keys:
            db.delete(existing)
            removed += 1
    audit(db, user, "Imported labor signals CSV", f"{inserted} inserted, {updated} updated, {removed} stale uploaded rows removed")
    return {"imported": inserted, "updated": updated, "removed": removed, "total": len(normalized)}


def import_employment_indicators_csv(content: str, user: dict, db: Session):
    if len(content.encode("utf-8")) > 5_000_000:
        raise HTTPException(status_code=413, detail="CSV import is limited to 5 MB")
    reader = csv.DictReader(io.StringIO(content.lstrip("\ufeff"), newline=""))
    headers = [header.strip().casefold() if isinstance(header, str) else "" for header in (reader.fieldnames or [])]
    required = {"geography", "occupation_group", "year", "value", "unit", "source", "source_url"}
    if not headers or any(not header for header in headers) or len(headers) != len(set(headers)):
        raise HTTPException(status_code=422, detail="CSV must have a header row with unique, nonblank column names")
    missing = required - set(headers)
    extra = set(headers) - required
    if missing or extra:
        details = []
        if missing:
            details.append(f"missing columns: {', '.join(sorted(missing))}")
        if extra:
            details.append(f"unsupported columns: {', '.join(sorted(extra))}")
        raise HTTPException(status_code=422, detail="Employment-indicator CSV " + "; ".join(details))
    reader.fieldnames = headers
    rows = list(reader)
    if not rows:
        raise HTTPException(status_code=422, detail="CSV has no data rows")
    normalized = []
    seen = set()
    for line, raw in enumerate(rows, start=2):
        if None in raw:
            raise HTTPException(status_code=422, detail=f"CSV row {line} has more values than the header")
        try:
            item = EmploymentIndicatorCreate.model_validate(raw)
        except ValidationError as exc:
            errors = ", ".join(f"{'.'.join(str(part) for part in err['loc'])}: {err['msg']}" for err in exc.errors())
            raise HTTPException(status_code=422, detail=f"Employment-indicator CSV row {line} is invalid: {errors}") from exc
        key = (item.source.casefold(), item.geography.casefold(), item.occupation_group.casefold(), item.year)
        if key in seen:
            raise HTTPException(status_code=422, detail=f"CSV contains a duplicate geography/occupation/year observation at row {line}")
        seen.add(key)
        normalized.append(item)
    sources = {item.source.casefold() for item in normalized}
    if len(sources) != 1:
        raise HTTPException(status_code=422, detail="Each import must contain observations from exactly one source")
    inserted = updated = 0
    for item in normalized:
        values = item.model_dump()
        value = values.pop("value")
        unit = values.pop("unit")
        values["employed_persons"] = value * 1000 if unit == "thousands" else value
        values["unit"] = "persons"
        existing = db.query(EmploymentIndicator).filter(
            func.lower(EmploymentIndicator.source) == item.source.casefold(),
            func.lower(EmploymentIndicator.geography) == item.geography.casefold(),
            func.lower(EmploymentIndicator.occupation_group) == item.occupation_group.casefold(),
            EmploymentIndicator.year == item.year,
        ).first()
        if existing:
            for field, field_value in values.items():
                setattr(existing, field, field_value)
            updated += 1
        else:
            db.add(EmploymentIndicator(**values))
            inserted += 1
    db.commit()
    audit(db, user, "Imported PSA employment indicators", f"{inserted} inserted, {updated} updated; separate from vacancy signals")
    return {"imported": inserted, "updated": updated, "total": len(normalized), "unit": "persons", "usedForVacancyZScores": False}


@app.post("/api/import/{kind}")
def import_csv(kind: str, payload: dict, user: dict = Depends(current_user), db: Session = Depends(get_db)):
    if kind == "labor-signals":
        require_roles(user, {"admin", "analyst"})
    elif kind == "employment-indicators":
        require_roles(user, {"admin", "analyst"})
    elif kind in {"students", "graduates"}:
        require_roles(user, {"admin", "institution"})
    else:
        raise HTTPException(status_code=404, detail="Import type must be students, graduates, labor-signals, or employment-indicators")
    content = payload.get("csv")
    if not isinstance(content, str) or not content.strip():
        raise HTTPException(status_code=422, detail="Provide CSV text in the csv field")
    if kind == "labor-signals":
        return import_labor_signals_csv(content, user, db)
    if kind == "employment-indicators":
        return import_employment_indicators_csv(content, user, db)
    if len(content.encode("utf-8")) > 5_000_000:
        raise HTTPException(status_code=413, detail="CSV import is limited to 5 MB")
    try:
        records = list(csv.DictReader(io.StringIO(content)))
    except csv.Error as exc:
        raise HTTPException(status_code=422, detail="Invalid CSV file") from exc
    if not records:
        raise HTTPException(status_code=422, detail="CSV has no data rows")
    rows = []
    try:
        for record in records:
            if kind == "students":
                item = StudentCreate.model_validate(record)
                ensure_user_can_edit_institution(user, item.institution_id)
                validate_program_institution(db, item.program_id, item.institution_id)
                rows.append(Student(**student_values(item)))
            else:
                item = GraduateCreate.model_validate(record)
                ensure_user_can_edit_institution(user, item.institution_id)
                validate_program_institution(db, item.program_id, item.institution_id)
                rows.append(Graduate(**item.model_dump()))
    except ValidationError as exc:
        raise HTTPException(status_code=422, detail="CSV row validation failed; check required fields, value ranges, and consent flags") from exc
    existing_ids = {row[0] for row in db.query((Student if kind == "students" else Graduate).id).filter((Student if kind == "students" else Graduate).id.in_([item.id for item in rows])).all()}
    if existing_ids:
        raise HTTPException(status_code=409, detail=f"Record IDs already exist: {', '.join(sorted(existing_ids))}")
    db.add_all(rows)
    db.commit()
    audit(db, user, f"Imported {kind} CSV", f"{len(rows)} rows")
    return {"imported": len(rows)}


@app.get("/api/export/{kind}.csv")
def export_csv(kind: str, user: dict = Depends(current_user), db: Session = Depends(get_db)):
    if kind == "students":
        require_roles(user, {"admin", "institution"})
    elif kind == "graduates":
        require_roles(user, {"admin", "analyst", "institution"})
    else:
        raise HTTPException(status_code=404, detail="Export type must be students or graduates")
    model = Student if kind == "students" else Graduate
    ids = scoped_institution_ids(db, user)
    rows = db.query(model).filter(model.institution_id.in_(ids)).all()
    output = io.StringIO()
    fields = ["id", "name", "institution_id", "program_id", "year_level", "gpa", "attendance", "milestones", "status"] if kind == "students" else ["id", "name", "institution_id", "program_id", "graduation_year", "employed", "matched", "occupation", "skill_tags"]
    writer = csv.DictWriter(output, fieldnames=fields)
    writer.writeheader()
    for row in rows:
        values = {field: getattr(row, field) for field in fields}
        if kind == "graduates":
            values["matched"] = row.employed and row.matched
        writer.writerow(values)
    audit(db, user, f"Exported {kind} CSV", f"{len(rows)} rows")
    return StreamingResponse(iter([output.getvalue()]), media_type="text/csv", headers={"Content-Disposition": f'attachment; filename="{kind}.csv"'})


@app.get("/api/reports/summary")
def summary_report(user: dict = Depends(current_user), db: Session = Depends(get_db)):
    require_roles(user, {"admin", "analyst", "institution"})
    ids = scoped_institution_ids(db, user)
    programs = db.query(Program).filter(Program.institution_id.in_(ids)).all()
    graduates = db.query(Graduate).filter(Graduate.institution_id.in_(ids)).all()
    open_alerts = db.query(func.count(Alert.id)).join(Student, Alert.student_id == Student.id).filter(Student.institution_id.in_(ids), Alert.resolved.is_(False)).scalar() or 0
    intervention_count = db.query(func.count(Intervention.id)).join(Student, Intervention.student_id == Student.id).filter(Student.institution_id.in_(ids)).scalar() or 0
    completed_interventions = db.query(func.count(Intervention.id)).join(Student, Intervention.student_id == Student.id).filter(Student.institution_id.in_(ids), Intervention.status == "Completed").scalar() or 0
    employed = sum(1 for row in graduates if row.employed)
    matched = sum(1 for row in graduates if row.employed and row.matched)
    deliverables = db.query(ProjectDeliverable).all()
    report = {
        "generatedAt": datetime.now(timezone.utc).isoformat(),
        "region": "Negros Island Region",
        "institutions": len(ids),
        "studentCount": db.query(func.count(Student.id)).filter(Student.institution_id.in_(ids)).scalar() or 0,
        "graduateCount": len(graduates),
        "employmentRate": round(employed / len(graduates) * 100, 1) if graduates else 0,
        "matchRate": round(matched / employed * 100, 1) if employed else 0,
        "programCount": len(programs),
        "openAlerts": open_alerts,
        "interventionCount": intervention_count,
        "completedInterventions": completed_interventions,
        "projectDeliverableCount": len(deliverables),
        "projectDeliverablesSubmitted": sum(row.status == "Submitted" for row in deliverables),
        "projectDeliverablesVerified": sum(row.status == "Verified" for row in deliverables),
        "projectDeliverablesBlocked": sum(row.status == "Blocked" for row in deliverables),
    }
    audit(db, user, "Generated summary report", "NIR pilot summary")
    return report
