from datetime import datetime
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, Field, field_validator


class DocumentStatus(StrEnum):
    queued = "queued"
    converting = "converting"
    converted = "converted"
    needs_ocr = "needs_ocr"
    extracting = "extracting"
    done = "done"
    failed = "failed"


class Location(BaseModel):
    city: str | None = None
    country: str | None = None


class Experience(BaseModel):
    company: str | None = None
    title: str | None = None
    start: str | None = None
    end: str | None = None
    current: bool | None = None
    description: str | None = None
    location: Location | None = None
    responsibilities: list[str] = Field(default_factory=list)


class Education(BaseModel):
    institution: str | None = None
    degree: str | None = None
    field: str | None = None
    start: str | None = None
    end: str | None = None


class Language(BaseModel):
    language: str | None = None
    level: str | None = None


class Certification(BaseModel):
    name: str | None = None
    issuer: str | None = None
    date: str | None = None
    identifier: str | None = None


class QualityAssessment(BaseModel):
    """The model's own read of the CV as a document, returned by the same extraction call.

    It grades the document, never the person, and the offline parser leaves it ``None``.
    """

    score: int | None = None
    verdict: str | None = None
    gaps: list[str] = Field(default_factory=list)
    flags: list[str] = Field(default_factory=list)

    @field_validator("score")
    @classmethod
    def _keep_score_in_range(cls, value: int | None) -> int | None:
        # Models overshoot; a 0-10 badge must never render 14.
        return None if value is None else max(0, min(10, value))


class CVProfile(BaseModel):
    """Extraction contract. Every scalar is optional: the model must be able to say "unknown".

    Never add defaults for scalar fields -- a defaulted full_name becomes a fabricated candidate.
    """

    full_name: str | None = None
    first_name: str | None = None
    last_name: str | None = None
    date_of_birth: datetime | None = None
    age_at_time_of_resume: int | None = None
    marital_status: str | None = None
    email: str | None = None
    phone: str | None = None
    location: str | None = None
    city: str | None = None
    country: str | None = None
    source_language: str | None = None
    links: list[str] = Field(default_factory=list)
    skills: list[str] = Field(default_factory=list)
    summary: str | None = None
    experiences: list[Experience] = Field(default_factory=list)
    education: list[Education] = Field(default_factory=list)
    certifications: list[Certification] = Field(default_factory=list)
    languages: list[Language] = Field(default_factory=list)
    # Absent, never guessed: the offline parser leaves it None, and so does a model that skips it.
    quality: QualityAssessment | None = None


class DocumentStep(BaseModel):
    status: str
    at: datetime | None = None
    error: str | None = None
    reason: str | None = None
    path: str | None = None
    chars: int | None = None


class DocumentResponse(BaseModel):
    id: str
    status: DocumentStatus
    original_filename: str | None = None
    error: str | None = None
    tokens_used: int = 0
    retention_until: datetime | None = None
    # Text source ("markitdown" vs "rapidocr") and per-step progress, so the upload
    # page's workflow queue can report the processing as it actually happens.
    converter: str | None = None
    steps: dict[str, DocumentStep] = Field(default_factory=dict)


class CandidateResponse(BaseModel):
    id: str
    document_id: str
    full_name: str | None = None
    email: str | None = None
    phone: str | None = None
    location: str | None = None
    links: list[str] = Field(default_factory=list)
    skills: list[str] = Field(default_factory=list)
    summary: str | None = None
    experiences: list[Experience] = Field(default_factory=list)
    education: list[Education] = Field(default_factory=list)
    certifications: list[Certification] = Field(default_factory=list)
    languages: list[Language] = Field(default_factory=list)
    extraction_model: str | None = None
    prompt_version: str | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None


class CandidateListItem(BaseModel):
    id: str
    document_id: str
    full_name: str | None = None
    email: str | None = None
    location: str | None = None
    skills: list[str] = Field(default_factory=list)
    experiences: list[Experience] = Field(default_factory=list)
    extraction_model: str | None = None
    # documents.converter: "markitdown" for the PDF text layer, "rapidocr" when OCR recovered it.
    converter: str | None = None
    favorite: bool = False
    # document_id of the oldest active row with the same email/phone identity key.
    duplicate_of: str | None = None
    # The AI score only: the verdict, gaps and flags stay on the profile endpoint.
    quality_score: int | None = None


class CandidateListResponse(BaseModel):
    items: list[CandidateListItem]
    total: int
    page: int
    page_size: int


class FavoriteUpdate(BaseModel):
    favorite: bool


class ChatMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=2000)


class ChatRequest(BaseModel):
    """The whole thread plus the filters it produced, so the model refines instead of re-parsing."""

    messages: list[ChatMessage] = Field(min_length=1, max_length=30)
    filters: dict = Field(default_factory=dict)


class RHFeedbackUpdate(BaseModel):
    felt_experience: str | None = None
    rh_judgment: str | None = Field(default=None, max_length=16)
    rh_rating: int = Field(default=0, ge=0, le=10)


# Editable view of candidate_profiles: the shape GET /profile returns.
class ProfileContactUpdate(BaseModel):
    email: str | None = None
    location: Location | None = None


class ProfileExperienceUpdate(BaseModel):
    job_title: str | None = None
    company: str | None = None
    location: Location | None = None
    start_date: str | None = None
    end_date: str | None = None
    is_current: bool = False
    responsibilities: list[str] = Field(default_factory=list)


class ProfileEducationUpdate(BaseModel):
    institution: str | None = None
    degree: str | None = None
    field: str | None = None
    start_date: str | None = None
    end_date: str | None = None


class ProfileUpdate(BaseModel):
    full_name: str | None = None
    first_name: str | None = None
    last_name: str | None = None
    contact: ProfileContactUpdate = Field(default_factory=ProfileContactUpdate)
    work_experience: list[ProfileExperienceUpdate] = Field(default_factory=list)
    skills: list[str] = Field(default_factory=list)
    summary: str | None = None
    links: list[str] = Field(default_factory=list)
    education: list[ProfileEducationUpdate] = Field(default_factory=list)
    certifications: list[Certification] = Field(default_factory=list)
    languages: list[Language] = Field(default_factory=list)
