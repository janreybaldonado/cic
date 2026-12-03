import re
from datetime import date
from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator


class LoginRequest(BaseModel):
    email: str = Field(max_length=254)
    password: str

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value):
        value = value.strip().casefold()
        if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", value):
            raise ValueError("Enter a valid email address")
        return value


class LaborSignalCreate(BaseModel):
    occupation: str = Field(min_length=1, max_length=200)
    category: str = Field(min_length=1, max_length=100)
    vacancies: int = Field(ge=0)
    monthly_growth: float = 0
    province: str = Field(min_length=1, max_length=100)
    source: str = Field(min_length=1, max_length=200)
    reporting_period: str = Field(default="Unspecified", min_length=1, max_length=40)
    source_url: str = Field(default="", max_length=1000)
    skill_tags: str = Field(default="", max_length=1000)

    @field_validator("occupation", "category", "province", "source", "reporting_period")
    @classmethod
    def require_nonblank_text(cls, value):
        if not value.strip():
            raise ValueError("This field must not be blank")
        return value.strip()

    @field_validator("source_url")
    @classmethod
    def validate_source_url(cls, value):
        value = value.strip()
        if value and not re.fullmatch(r"https?://[^\s]+", value):
            raise ValueError("Source URL must be an absolute HTTP or HTTPS URL")
        return value


class AlertCreate(BaseModel):
    student_id: str
    severity: str = "Medium"
    message: str


class InstitutionCreate(BaseModel):
    id: str
    name: str
    province: str
    short_name: str
    campuses: list[str] = Field(default_factory=list)


class ProgramCreate(BaseModel):
    id: str
    institution_id: str
    name: str
    category: str
    graduates: int = Field(ge=0)
    employed: int = Field(ge=0)
    underemployed: int = Field(ge=0)
    enrollment: int = Field(ge=0)
    base_capacity: int = Field(ge=0)
    demand: int = Field(ge=0)
    skill_tags: str = Field(default="", max_length=1000)


class StudentCreate(BaseModel):
    id: str
    name: str
    institution_id: str
    program_id: str
    year_level: int = Field(ge=1, le=8)
    gpa: float = Field(ge=1, le=5)
    attendance: float = Field(ge=0, le=100)
    milestones: int = Field(ge=0, le=5)
    status: str = "Healthy"
    contact_email: str | None = Field(default=None, max_length=254)
    contact_phone: str | None = Field(default=None, max_length=40)
    notification_consent: bool = False

    @field_validator("contact_email")
    @classmethod
    def validate_contact_email(cls, value):
        if value and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", value):
            raise ValueError("Contact email must be a valid email address")
        return value

    @field_validator("contact_phone")
    @classmethod
    def validate_contact_phone(cls, value):
        if value and not re.fullmatch(r"\+?[0-9][0-9 ()-]{6,38}", value):
            raise ValueError("Contact phone must contain a valid phone number")
        return value

    @model_validator(mode="after")
    def require_consent_for_contact(self):
        if (self.contact_email or self.contact_phone) and not self.notification_consent:
            raise ValueError("Contact details require explicit notification consent")
        return self


class GraduateCreate(BaseModel):
    id: str
    name: str
    institution_id: str
    program_id: str
    graduation_year: int = Field(ge=1950, le=2100)
    employed: bool
    matched: bool
    occupation: str
    skill_tags: str = Field(default="", max_length=1000)

    @model_validator(mode="after")
    def require_employment_for_degree_match(self):
        if self.matched and not self.employed:
            raise ValueError("A graduate must be employed to be marked degree-matched")
        return self


class CapacityPlanGenerate(BaseModel):
    academic_year: str = Field(pattern=r"^\d{4}-\d{4}$")
    term: str = Field(min_length=1, max_length=40)


class CapacityPlanApproval(BaseModel):
    approved_capacity: int = Field(ge=0, le=100000)


class SkillTagsUpdate(BaseModel):
    skill_tags: str = Field(max_length=1000)


class UserCreate(BaseModel):
    email: str = Field(min_length=6, max_length=254)
    password: str = Field(min_length=12, max_length=200)
    name: str = Field(min_length=2, max_length=200)
    role: str
    institution_id: str | None = None

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value):
        value = value.strip().casefold()
        if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", value):
            raise ValueError("Enter a valid email address")
        return value


class PasswordChange(BaseModel):
    current_password: str
    new_password: str = Field(min_length=12, max_length=200)


DeliverableStatus = Literal["Not started", "In progress", "Blocked", "Submitted", "Verified"]


class ProjectDeliverableCreate(BaseModel):
    category: str = Field(min_length=1, max_length=100)
    title: str = Field(min_length=1, max_length=200)
    description: str = Field(min_length=1, max_length=4000)
    owner_role: str = Field(default="", max_length=100)
    target_date: date | None = None
    status: DeliverableStatus = "Not started"
    evidence_reference: str = Field(default="", max_length=2000)
    notes: str = Field(default="", max_length=4000)

    @field_validator("category", "title", "description")
    @classmethod
    def require_deliverable_text(cls, value):
        value = value.strip()
        if not value:
            raise ValueError("This field must not be blank")
        return value

    @field_validator("owner_role")
    @classmethod
    def trim_deliverable_owner(cls, value):
        return value.strip()


class ProjectDeliverableUpdate(BaseModel):
    category: str | None = Field(default=None, min_length=1, max_length=100)
    title: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = Field(default=None, min_length=1, max_length=4000)
    owner_role: str | None = Field(default=None, max_length=100)
    target_date: date | None = None
    status: DeliverableStatus | None = None
    evidence_reference: str | None = Field(default=None, max_length=2000)
    notes: str | None = Field(default=None, max_length=4000)

    @field_validator("category", "title", "description")
    @classmethod
    def require_nonblank_optional_deliverable_text(cls, value):
        if value is None:
            return value
        value = value.strip()
        if not value:
            raise ValueError("This field must not be blank")
        return value

    @field_validator("owner_role", "evidence_reference", "notes")
    @classmethod
    def trim_optional_deliverable_text(cls, value):
        return value.strip() if value is not None else value
