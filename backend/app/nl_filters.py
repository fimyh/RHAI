"""Natural-language search: one prompt drives a short conversation that maintains the filter object
`GET /candidates` takes.

The model only proposes values. The filters it returns are untrusted and run through `clean_filters`,
the reply is capped, and the caller shows the result for editing before any query runs.
"""

import json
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

SYSTEM_PROMPT = """You are a recruiting search assistant. You chat briefly with the recruiter and
maintain the candidate search filters that drive the results table.
Reply with one JSON object only: {"reply": string, "filters": object}. No commentary outside it.

Keys filters may hold (all optional, omit when the conversation does not constrain it):
- name, email, phone, city, country, company, role, school, degree, language, certification,
  summary (CV summary), notes (the recruiter's felt experience), judgment (the recruiter's verdict),
  source_language ("fr" or "en"), extraction_model: text
- skills: array of skill names; the candidate must have all of them
- min_rating, max_rating: the recruiter's rating, integer 0-10
- min_quality, max_quality: the AI quality score of the CV, integer 0-10
- imported_from, imported_to: dates YYYY-MM-DD

Rules: filters are AND-ed, so only return a key the conversation really constrains. Keep every
filter still wanted, drop one the recruiter cancels ("no rating after all") and replace a value
when they correct it. Country must be English ("Maroc" -> "Morocco"). Never invent a value and never
add a key outside this list. If the sentence gives no explicit period, leave the date keys out.
`reply` is one or two short sentences: what you searched, or a short clarifying question. If the
message is only conversation with no search intent, keep the current filters and answer briefly."""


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


def _user_prompt(messages: list[dict], filters: dict) -> str:
    lines = ["Conversation:"]
    lines += [f"{message['role']}: {message['content']}" for message in messages]
    lines += ["", "Current filters: " + json.dumps(filters, ensure_ascii=False)]
    return "\n".join(lines)


async def chat_search(messages: list[dict], filters: dict) -> tuple[str, dict]:
    """Return the assistant's short reply and the complete filter set for the whole thread."""
    # The caller's filters are untrusted too: keep only the keys `_filter_query` understands.
    current = clean_filters(filters)
    client = LLMJSONClient()
    try:
        raw = await client.complete_json(
            SYSTEM_PROMPT, _user_prompt(messages, current), max_tokens=800
        )
    finally:
        await client.aclose()
    reply = raw.get("reply") if isinstance(raw, dict) else None
    return (
        reply.strip()[:400] if isinstance(reply, str) else "",
        clean_filters(raw.get("filters") if isinstance(raw, dict) else None),
    )


SUMMARIZE_SYSTEM_PROMPT = """You are a recruiting search assistant. The user asked a question and
we found matching candidates. Summarize the results in 3-5 short bullet points.

Rules:
- Group by what matters: location, skills, experience level, rating, quality.
- Mention counts: "3 candidates in Casablanca", "5 with Python + Django".
- Highlight standout profiles: highest rating, most skills, etc.
- Keep it concise — the recruiter scans this to decide next steps.
- Never invent candidates or details not in the data.
- Reply with one JSON object only: {"summary": string}. No commentary outside it."""


async def summarize_results(
    candidates: list[dict], query: str, filters: dict
) -> str:
    """Summarize search results for the recruiter."""
    if not candidates:
        return "No candidates matched your criteria."
    # Build a compact representation for the LLM
    items = []
    for c in candidates[:20]:  # cap at 20 for token budget
        items.append({
            "name": c.get("full_name"),
            "city": c.get("city"),
            "country": c.get("country"),
            "skills": c.get("skills", [])[:8],
            "experiences": [
                {"title": e.get("title"), "company": e.get("company")}
                for e in c.get("experiences", [])[:2]
            ],
            "rating": c.get("rh_rating"),
            "quality": c.get("quality", {}).get("score") if c.get("quality") else None,
        })
    user_prompt = f"""Query: {query}
Filters applied: {json.dumps(filters, ensure_ascii=False)}
Candidates found: {len(candidates)}
Candidate details:
{json.dumps(items, ensure_ascii=False)}"""
    client = LLMJSONClient()
    try:
        raw = await client.complete_json(
            SUMMARIZE_SYSTEM_PROMPT, user_prompt, max_tokens=600
        )
    finally:
        await client.aclose()
    summary = raw.get("summary") if isinstance(raw, dict) else None
    return summary.strip()[:800] if isinstance(summary, str) else f"Found {len(candidates)} candidates."
