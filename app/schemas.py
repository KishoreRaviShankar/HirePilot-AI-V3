from pydantic import BaseModel, Field, field_validator, ConfigDict
from typing import Optional

class CandidateProfile(BaseModel):
    full_name: str = ""
    email: str = ""
    phone: str = ""
    location: str = ""
    professional_summary: str = ""
    skills: list[str] = Field(default_factory=list)
    technical_skills: list[str] = Field(default_factory=list)
    non_technical_skills: list[str] = Field(default_factory=list)
    missing_information: list[str] = Field(default_factory=list)
    experience: list[dict] = Field(default_factory=list)
    education: list[dict] = Field(default_factory=list)
    projects: list[dict] = Field(default_factory=list)
    certifications: list[str] = Field(default_factory=list)

class JobCreate(BaseModel):
    title: str = Field(min_length=1, max_length=250)
    company: str = Field(default="Not specified", max_length=250)
    location: str = Field(default="Not specified", max_length=250)
    description: str = Field(min_length=1, max_length=50000)
    url: str = Field(default="", max_length=1000)
    source: str = Field(default="Manual", max_length=120)

class MatchResult(BaseModel):
    score: int = Field(ge=0, le=100)
    explanation: str
    strengths: list[str] = Field(default_factory=list)
    missing_skills: list[str] = Field(default_factory=list)
    recommendation: str = ""

class ApplicationUpdate(BaseModel):
    status: str
    notes: Optional[str] = None
    confirmation_reference: str = ""
    follow_up_date: Optional[str] = None

class ConfirmApplied(BaseModel):
    confirmed: bool
    confirmation_reference: str = ""
    notes: str = ""

class SourceCreate(BaseModel):
    name: str = Field(min_length=2, max_length=200)
    url: str = Field(min_length=10, max_length=1000)

class SourceUpdate(BaseModel):
    enabled: bool

class JobFilters(BaseModel):
    q: str = ""
