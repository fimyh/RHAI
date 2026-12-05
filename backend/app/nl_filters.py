"""Natural-language search: one prompt turns a sentence into the filter object `GET /candidates` takes.

The model only proposes values. The reply is untrusted and runs through `clean_filters`, and the
caller shows the result for editing before any query runs.
"""

from datetime import date

from app.llm_extractor import LLMJSONClient

TEXT_FIELDS = (
    "name",
    "email",
    "phone",
    "company",
    "role",
    "school",
    "degree",
    "language",
    "certification",
    "city",
    "country",
    "summary",
    "source_language",
    "extraction_model",
    "judgment",
    "notes",
)
NUMBER_FIELDS = ("min_rating", "max_rating", "min_quality", "max_quality")
DATE_FIELDS = ("imported_from", "imported_to")

SYSTEM_PROMPT = """You translate one recruiter sentence into candidate search filters.
Reply with one JSON object only, no commentary.

Keys (all optional, omit or null when the sentence does not constrain it):
- name, email, phone, city, country, company, role, school, degree, language, certification,
  summary (CV summary), notes (the recruiter's felt experience), judgment (the recruiter's verdict),
  source_language ("fr" or "en"), extraction_model: text
- skills: array of skill names; the candidate must have all of them
- min_rating, max_rating: the recruiter's rating, integer 0-10
- min_quality, max_quality: the AI quality score of the CV, integer 0-10
- imported_from, imported_to: dates YYYY-MM-DD

Rules: every key is AND-ed, so only return a key the sentence really constrains. Country must be
English ("Maroc" -> "Morocco"). Never invent a value and never add a key outside this list. If the
sentence gives no explicit period, leave the date keys out."""


def clean_filters(raw: object) -> dict:
    """Keep only the keys `_filter_query` knows and coerce them; the model's reply is untrusted."""
    if not isinstance(raw, dict):
        return {}
    out: dict = {}
    for key in TEXT_FIELDS:
        value = raw.get(key)
        if isinstance(value, str) and value.strip():
            out[key] = value.strip()
    for key in NUMBER_FIELDS:
        try:
            number = int(float(raw.get(key)))
        except (TypeError, ValueError):
            continue
        if 0 <= number <= 10:
            out[key] = number
    for key in DATE_FIELDS:
        value = raw.get(key)
        if not isinstance(value, str):
            continue
        try:
            out[key] = date.fromisoformat(value.strip()).isoformat()
        except ValueError:
            continue
    skills = raw.get("skills")
    if isinstance(skills, str):
        skills = skills.split(",")
    if isinstance(skills, list):
        cleaned = [skill.strip() for skill in skills if isinstance(skill, str) and skill.strip()]
        if cleaned:
            out["skills"] = cleaned[:20]
    return out


async def parse_query(query: str) -> dict:
    client = LLMJSONClient()
    try:
        raw = await client.complete_json(SYSTEM_PROMPT, query, max_tokens=512)
    finally:
        await client.aclose()
    return clean_filters(raw)
