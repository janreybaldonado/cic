from datetime import datetime, timezone

from sqlalchemy import Boolean, Column, Date, DateTime, Float, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import relationship

from .db import Base


class Institution(Base):
    __tablename__ = "institutions"
    id = Column(String, primary_key=True)
    name = Column(String, nullable=False)
    province = Column(String, nullable=False)
    short_name = Column(String, nullable=False)
    campuses = Column(Text, nullable=False, default="")
    programs = relationship("Program", back_populates="institution")
    students = relationship("Student", back_populates="institution")


class Program(Base):
    __tablename__ = "programs"
    id = Column(String, primary_key=True)
    institution_id = Column(String, ForeignKey("institutions.id"), nullable=False)
    name = Column(String, nullable=False)
    category = Column(String, nullable=False)
    graduates = Column(Integer, default=0)
    employed = Column(Integer, default=0)
    underemployed = Column(Integer, default=0)
    enrollment = Column(Integer, default=0)
    base_capacity = Column(Integer, default=0)
    demand = Column(Integer, default=0)
    skill_tags = Column(Text, nullable=False, default="")
    institution = relationship("Institution", back_populates="programs")


class Student(Base):
    __tablename__ = "students"
    id = Column(String, primary_key=True)
    name = Column(String, nullable=False)
    institution_id = Column(String, ForeignKey("institutions.id"), nullable=False)
    program_id = Column(String, ForeignKey("programs.id"), nullable=False)
    year_level = Column(Integer, nullable=False)
    gpa = Column(Float, nullable=False)
    attendance = Column(Float, nullable=False)
    milestones = Column(Integer, nullable=False)
    status = Column(String, nullable=False, default="Healthy")
    contact_email_enc = Column(Text, nullable=True)
    contact_phone_enc = Column(Text, nullable=True)
    notification_consent = Column(Boolean, nullable=False, default=False)
    institution = relationship("Institution", back_populates="students")


class Graduate(Base):
    __tablename__ = "graduates"
    id = Column(String, primary_key=True)
    name = Column(String, nullable=False)
    institution_id = Column(String, ForeignKey("institutions.id"), nullable=False)
    program_id = Column(String, ForeignKey("programs.id"), nullable=False)
    graduation_year = Column(Integer, nullable=False)
    employed = Column(Boolean, default=False)
    matched = Column(Boolean, default=False)
    occupation = Column(String, nullable=False)
    skill_tags = Column(Text, nullable=False, default="")


class LaborSignal(Base):
    __tablename__ = "labor_signals"
    id = Column(Integer, primary_key=True, autoincrement=True)
    occupation = Column(String, nullable=False)
    category = Column(String, nullable=False)
    vacancies = Column(Integer, nullable=False)
    monthly_growth = Column(Float, nullable=False)
    province = Column(String, nullable=False)
    source = Column(String, nullable=False)
    reporting_period = Column(String(40), nullable=False, default="Unspecified")
    source_url = Column(String(1000), nullable=False, default="")
    source_type = Column(String(20), nullable=False, default="unverified")
    skill_tags = Column(Text, nullable=False, default="")


class EmploymentIndicator(Base):
    __tablename__ = "employment_indicators"
    __table_args__ = (UniqueConstraint("source", "geography", "occupation_group", "year", name="uq_employment_indicator_observation"),)
    id = Column(Integer, primary_key=True, autoincrement=True)
    geography = Column(String(120), nullable=False)
    occupation_group = Column(String(160), nullable=False)
    year = Column(Integer, nullable=False)
    employed_persons = Column(Float, nullable=False)
    source = Column(String(200), nullable=False)
    source_url = Column(String(1000), nullable=False)
    unit = Column(String(40), nullable=False, default="persons")


class CapacityPlan(Base):
    __tablename__ = "capacity_plans"
    __table_args__ = (UniqueConstraint("program_id", "academic_year", "term", name="uq_capacity_plan_period"),)
    id = Column(String, primary_key=True)
    program_id = Column(String, ForeignKey("programs.id"), nullable=False)
    academic_year = Column(String, nullable=False)
    term = Column(String, nullable=False)
    proposed_capacity = Column(Integer, nullable=False)
    approved_capacity = Column(Integer, nullable=True)
    status = Column(String, nullable=False, default="Proposed")
    rationale = Column(Text, nullable=False)
    created_by = Column(String, nullable=False)


class NotificationDelivery(Base):
    __tablename__ = "notification_deliveries"
    __table_args__ = (UniqueConstraint("alert_id", "channel", name="uq_notification_alert_channel"),)
    id = Column(String, primary_key=True)
    alert_id = Column(String, ForeignKey("alerts.id"), nullable=False)
    student_id = Column(String, ForeignKey("students.id"), nullable=False)
    channel = Column(String, nullable=False)
    status = Column(String, nullable=False)
    result = Column(Text, nullable=False, default="")
    attempt_count = Column(Integer, nullable=False, default=0)
    created_at = Column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    updated_at = Column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))


class Alert(Base):
    __tablename__ = "alerts"
    id = Column(String, primary_key=True)
    student_id = Column(String, ForeignKey("students.id"), nullable=False)
    severity = Column(String, nullable=False)
    message = Column(Text, nullable=False)
    resolved = Column(Boolean, default=False)


class Intervention(Base):
    __tablename__ = "interventions"
    id = Column(String, primary_key=True)
    student_id = Column(String, ForeignKey("students.id"), nullable=False)
    alert_id = Column(String, ForeignKey("alerts.id"), nullable=True)
    intervention_type = Column(String(100), nullable=False)
    notes = Column(Text, nullable=False, default="")
    status = Column(String(20), nullable=False, default="Planned")
    follow_up_date = Column(Date, nullable=True)
    created_by = Column(String, nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))


class User(Base):
    __tablename__ = "users"
    __table_args__ = (UniqueConstraint("email", name="uq_users_email"),)
    id = Column(String, primary_key=True)
    username = Column(String, unique=True, nullable=False)
    email = Column(String(254), nullable=False)
    password_hash = Column(String, nullable=False)
    name = Column(String, nullable=False)
    role = Column(String, nullable=False)
    institution_id = Column(String, nullable=True)


class Audit(Base):
    __tablename__ = "audit_logs"
    id = Column(Integer, primary_key=True, autoincrement=True)
    actor = Column(String, nullable=False)
    role = Column(String, nullable=False)
    action = Column(String, nullable=False)
    details = Column(Text, nullable=False)


class SystemSetting(Base):
    __tablename__ = "system_settings"
    key = Column(String, primary_key=True)
    value = Column(String, nullable=False)


class ProjectDeliverable(Base):
    __tablename__ = "project_deliverables"
    id = Column(String, primary_key=True)
    category = Column(String(100), nullable=False)
    title = Column(String(200), nullable=False)
    description = Column(Text, nullable=False)
    owner_role = Column(String(100), nullable=False, default="")
    target_date = Column(Date, nullable=True)
    status = Column(String(20), nullable=False, default="Not started")
    evidence_reference = Column(Text, nullable=False, default="")
    notes = Column(Text, nullable=False, default="")
    updated_at = Column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    updated_by = Column(String(254), nullable=False, default="System")
