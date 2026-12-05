"""Same-person detection across documents: SHA-256 dedupe cannot see a re-saved PDF."""

import hashlib
import re


def identity_key(email: str | None, phone: str | None) -> str | None:
    """Lowercased email, else phone digits, hashed so the stored field holds no PII."""
    if email and email.strip():
        raw = f"email:{email.strip().lower()}"
    else:
        digits = re.sub(r"\D", "", phone or "")
        if not digits:
            return None
        raw = f"phone:{digits}"
    return hashlib.sha256(raw.encode()).hexdigest()


async def duplicate_marker(db, document_id, email: str | None, phone: str | None) -> dict:
    """Fields to merge into a candidate: its key and, if another active row shares it, the oldest id."""
    key = identity_key(email, phone)
    if key is None:
        return {"dedupe_key": None, "duplicate_of": None}
    matches = (
        await db.candidates.find(
            {"dedupe_key": key, "document_id": {"$ne": document_id}, "archived": {"$ne": True}}
        )
        .sort("created_at", 1)
        .limit(1)
        .to_list(length=1)
    )
    return {
        "dedupe_key": key,
        "duplicate_of": str(matches[0]["document_id"]) if matches else None,
    }
