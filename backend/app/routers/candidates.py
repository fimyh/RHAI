import asyncio
import re
from datetime import UTC, datetime
from pathlib import Path

from bson import ObjectId
from bson.errors import InvalidId
from fastapi import APIRouter, HTTPException, Query, status

from app import config
from app.db import get_db
from app.models import (
    CVProfile,
    CandidateListItem,
    CandidateListResponse,
    Experience,
    FavoriteUpdate,
    Location,
    ProfileUpdate,
    RHFeedbackUpdate,
)
from app.profiles import build_candidate_profile

router = APIRouter(prefix="/candidates", tags=["candidates"])


def _now() -> datetime:
    return datetime.now(UTC)


def _oid(document_id: str) -> ObjectId:
    try:
        return ObjectId(document_id)
    except InvalidId:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "candidate not found")


def _to_list_item(doc: dict) -> CandidateListItem:
    return CandidateListItem(
        id=str(doc["_id"]),
        document_id=str(doc["document_id"]),
        full_name=doc.get("full_name"),
        email=doc.get("email"),
        location=doc.get("location"),
        skills=doc.get("skills", []),
        experiences=[Experience.model_validate(e) for e in doc.get("experiences", [])],
        extraction_model=doc.get("extraction_model"),
        favorite=doc.get("favorite", False),
    )


@router.get("", response_model=CandidateListResponse)
async def list_candidates(
    q: str | None = Query(default=None),
    favorite: bool | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=5, ge=1, le=100),
) -> CandidateListResponse:
    query: dict = {"archived": {"$ne": True}}
    if favorite is not None:
        query["favorite"] = favorite
    if q and q.strip():
        pattern = re.compile(re.escape(q.strip()), re.IGNORECASE)
        query["$or"] = [
            {"full_name": pattern},
            {"email": pattern},
            {"skills": pattern},
            {"experiences.title": pattern},
            {"experiences.company": pattern},
        ]
    col = get_db().candidates
    total = await col.count_documents(query)
    docs = await (
        col.find(query)
        .sort("created_at", -1)
        .skip((page - 1) * page_size)
        .limit(page_size)
        .to_list(length=page_size)
    )
    return CandidateListResponse(
        items=[_to_list_item(doc) for doc in docs],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.get("/{document_id}/profile")
async def get_candidate_profile(document_id: str) -> dict:
    oid = _oid(document_id)
    db = get_db()
    doc = await db.candidate_profiles.find_one(
        {"document_id": oid, "archived": {"$ne": True}}
    )
    if doc is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "profile not found")
    candidate = await db.candidates.find_one({"document_id": oid, "archived": {"$ne": True}}) or {}
    contact = doc.get("contact") or {}
    # Phone and date of birth stay out of the API; the UI needs only the normalized profile view.
    return {
        "document_id": str(doc["document_id"]),
        "full_name": doc.get("full_name"),
        "first_name": doc.get("first_name"),
        "last_name": doc.get("last_name"),
        "contact": {
            "email": contact.get("email"),
            "location": contact.get("location"),
        },
        "work_experience": doc.get("work_experience", []),
        "skills": doc.get("skills", []),
        "summary": doc.get("summary"),
        "links": doc.get("links", []),
        "education": doc.get("education", []),
        "certifications": doc.get("certifications", []),
        "languages": doc.get("languages", []),
        "metadata": doc.get("metadata", {}),
        "felt_experience": candidate.get("felt_experience"),
        "rh_judgment": candidate.get("rh_judgment"),
        "rh_rating": candidate.get("rh_rating"),
    }


def _month(value: str | None) -> str | None:
    return value[:7] if value else None


def _location_text(location: Location | None) -> str | None:
    if location is None:
        return None
    return ", ".join(part for part in (location.city, location.country) if part) or None


@router.put("/{document_id}/profile")
async def update_candidate_profile(document_id: str, update: ProfileUpdate) -> dict:
    """Edit the reduced profile view in place, keeping both collections in sync."""
    oid = _oid(document_id)
    db = get_db()
    candidate = await db.candidates.find_one({"document_id": oid, "archived": {"$ne": True}})
    profile_doc = await db.candidate_profiles.find_one(
        {"document_id": oid, "archived": {"$ne": True}}
    )
    if candidate is None or profile_doc is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "profile not found")

    contact = update.contact
    location = contact.location
    # Fields the reduced view cannot show (phone, DOB, age, marital status) keep their stored values.
    merged = CVProfile.model_validate(candidate).model_copy(
        update={
            "full_name": update.full_name,
            "first_name": update.first_name,
            "last_name": update.last_name,
            "email": contact.email,
            "city": location.city if location else None,
            "country": location.country if location else None,
            "location": _location_text(location),
            "skills": update.skills,
            "summary": update.summary,
            "links": update.links,
            "experiences": [
                Experience(
                    title=job.job_title,
                    company=job.company,
                    start=_month(job.start_date),
                    end=_month(job.end_date),
                    current=job.is_current,
                    location=job.location,
                    responsibilities=job.responsibilities,
                )
                for job in update.work_experience
            ],
            "education": [
                {
                    "institution": entry.institution,
                    "degree": entry.degree,
                    "field": entry.field,
                    "start": _month(entry.start_date),
                    "end": _month(entry.end_date),
                }
                for entry in update.education
            ],
            "certifications": update.certifications,
            "languages": update.languages,
        }
    )
    now = _now()
    await db.candidates.update_one(
        {"_id": candidate["_id"]},
        {"$set": {**merged.model_dump(mode="json"), "updated_at": now}},
    )
    meta = profile_doc.get("metadata") or {}
    projected = build_candidate_profile(
        merged,
        extraction_model=meta.get("extraction_model"),
        prompt_version=meta.get("prompt_version"),
        imported_at=meta.get("imported_at"),
    )
    await db.candidate_profiles.update_one(
        {"_id": profile_doc["_id"]},
        {"$set": {**projected, "updated_at": now}},
    )
    return await get_candidate_profile(document_id)


@router.patch("/{document_id}/favorite")
async def set_favorite(document_id: str, update: FavoriteUpdate) -> dict:
    oid = _oid(document_id)
    result = await get_db().candidates.update_one(
        {"document_id": oid, "archived": {"$ne": True}},
        {"$set": {"favorite": update.favorite, "updated_at": _now()}},
    )
    if result.modified_count == 0 and await get_db().candidates.find_one(
        {"document_id": oid, "favorite": update.favorite, "archived": {"$ne": True}}
    ) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "candidate not found")
    return {"document_id": document_id, "favorite": update.favorite}


@router.patch("/{document_id}/feedback")
async def set_rh_feedback(document_id: str, update: RHFeedbackUpdate) -> dict:
    """Store the RH's own notes and rating on the candidate record only."""
    oid = _oid(document_id)
    result = await get_db().candidates.update_one(
        {"document_id": oid, "archived": {"$ne": True}},
        {
            "$set": {
                "felt_experience": update.felt_experience,
                "rh_judgment": update.rh_judgment,
                "rh_rating": update.rh_rating,
                "updated_at": _now(),
            }
        },
    )
    if result.modified_count == 0 and await get_db().candidates.find_one(
        {"document_id": oid, "archived": {"$ne": True}}
    ) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "candidate not found")
    return {
        "document_id": document_id,
        "felt_experience": update.felt_experience,
        "rh_judgment": update.rh_judgment,
        "rh_rating": update.rh_rating,
    }


def _move_to_archive(doc: dict | None, directory: Path) -> None:
    if doc is None:
        return
    paths = []
    if doc.get("storage_ref"):
        paths.append(Path(doc["storage_ref"]))
    if doc.get("md_backup_ref"):
        paths.append(Path(doc["md_backup_ref"]))
    if doc.get("sha256"):
        paths.append(Path(config.MD_BACKUP_DIR) / f"{doc['sha256']}.md")
    directory.mkdir(parents=True, exist_ok=True)
    for path in paths:
        if path.is_file():
            path.replace(directory / path.name)


@router.delete("/{document_id}")
async def archive_candidate(document_id: str) -> dict:
    """Soft remove: keep the records, move the PDF and .md files to archive/."""
    oid = _oid(document_id)
    db = get_db()
    candidate = await db.candidates.find_one({"document_id": oid, "archived": {"$ne": True}})
    if candidate is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "candidate not found")
    doc = await db.documents.find_one({"_id": oid})
    await asyncio.to_thread(_move_to_archive, doc, Path(config.ARCHIVE_DIR))
    now = _now()
    fields = {"archived": True, "archived_at": now, "updated_at": now}
    await db.candidates.update_one({"_id": candidate["_id"]}, {"$set": fields})
    await db.candidate_profiles.update_one({"document_id": oid}, {"$set": fields})
    if doc is not None:
        await db.documents.update_one({"_id": oid}, {"$set": fields})
    return {"document_id": document_id, "archived": True}
