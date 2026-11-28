"""Project the extraction contract into the richer candidate_profiles document."""

import re
from datetime import UTC, datetime

from app.extraction import LocalMarkdownExtractor
from app.models import CVProfile, Experience, Location

SCHEMA_VERSION = "candidate-profile-v1"

_CURRENT = {"present", "current", "aujourd'hui", "aujourd’hui", "today"}


def _country(value: str | None) -> str | None:
    """Canonical country name in English, whatever the CV used."""
    if not value:
        return None
    key = LocalMarkdownExtractor._ascii_key(value)
    return LocalMarkdownExtractor.COUNTRY_VALUES.get(key, value)


def _utc(value: datetime | None) -> datetime | None:
    return value if value is None or value.tzinfo is not None else value.replace(tzinfo=UTC)


def _parse_date(value: str | None) -> datetime | None:
    if not value:
        return None
    text = value.strip()
    if not text or text.lower() in _CURRENT:
        return None
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        for fmt in ("%Y-%m-%d", "%Y-%m", "%Y"):
            try:
                parsed = datetime.strptime(text, fmt)
                break
            except ValueError:
                continue
        else:
            return None
    return parsed if parsed.tzinfo is not None else parsed.replace(tzinfo=UTC)


def _name_parts(profile: CVProfile) -> tuple[str | None, str | None]:
    first, last = profile.first_name, profile.last_name
    parts = (profile.full_name or "").split()
    if first is None and parts:
        first = parts[0]
    if last is None and len(parts) > 1:
        last = " ".join(parts[1:])
    return first, last


def _location(profile: CVProfile) -> Location | None:
    if profile.city or profile.country:
        return Location(city=profile.city, country=_country(profile.country))
    if not profile.location:
        return None
    parts = [part.strip() for part in profile.location.split(",") if part.strip()]
    if not parts:
        return None
    return Location(city=parts[0], country=_country(parts[-1] if len(parts) > 1 else None))


def _responsibilities(experience: Experience) -> list[str]:
    if experience.responsibilities:
        return experience.responsibilities
    if not experience.description:
        return []
    return [
        line.strip(" -•") for line in re.split(r"[\n•]", experience.description) if line.strip()
    ]


def _work_experience(profile: CVProfile) -> list[dict]:
    entries = []
    for experience in profile.experiences:
        # A job with an end date is not current, even when the model left the flag empty.
        current = experience.current if experience.current is not None else experience.end is None
        entries.append(
            {
                "job_title": experience.title,
                "company": experience.company,
                "location": experience.location.model_dump() if experience.location else None,
                "start_date": _parse_date(experience.start),
                "end_date": None if current else _parse_date(experience.end),
                "is_current": current,
                "responsibilities": _responsibilities(experience),
            }
        )
    return entries


def _education(profile: CVProfile) -> list[dict]:
    return [
        {
            "institution": entry.institution,
            "degree": entry.degree,
            "field": entry.field,
            "start_date": _parse_date(entry.start),
            "end_date": _parse_date(entry.end),
        }
        for entry in profile.education
    ]


def build_candidate_profile(
    profile: CVProfile,
    *,
    extraction_model: str,
    prompt_version: str,
    imported_at: datetime | None = None,
) -> dict:
    first_name, last_name = _name_parts(profile)
    location = _location(profile)
    return {
        "full_name": profile.full_name,
        "first_name": first_name,
        "last_name": last_name,
        "date_of_birth": _utc(profile.date_of_birth),
        "age_at_time_of_resume": profile.age_at_time_of_resume,
        "marital_status": profile.marital_status,
        "contact": {
            "email": profile.email,
            "phone": profile.phone,
            "location": location.model_dump() if location else None,
        },
        "work_experience": _work_experience(profile),
        "skills": profile.skills,
        "summary": profile.summary,
        "links": profile.links,
        "education": _education(profile),
        "certifications": [entry.model_dump(mode="json") for entry in profile.certifications],
        "languages": [entry.model_dump(mode="json") for entry in profile.languages],
        "metadata": {
            "source_language": profile.source_language,
            # Values are copied verbatim, never translated, so the output language matches the CV.
            "extracted_language": profile.source_language,
            "imported_at": imported_at or datetime.now(UTC),
            "schema_version": SCHEMA_VERSION,
            "extraction_model": extraction_model,
            "prompt_version": prompt_version,
        },
    }
