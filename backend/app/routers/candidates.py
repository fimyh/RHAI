import asyncio
import re
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path

from bson import ObjectId
from bson.errors import InvalidId
from fastapi import APIRouter, Depends, HTTPException, Query, Request, status

from app import config
from app.auth import require_permissions
from app.db import get_db
from app.dedupe import duplicate_marker
from app.extraction import canonical_country
from app.masking import mask_email, scrub_text
from app.models import (
    CVProfile,
    CandidateListItem,
    CandidateListResponse,
    ChatRequest,
    Experience,
    FavoriteUpdate,
    Location,
    ProfileUpdate,
    RHFeedbackUpdate,
)
from app.models import DocumentStatus
from app.nl_filters import chat_search, summarize_results
from app.profiles import build_candidate_profile
from app.workflow_log import record

router = APIRouter(prefix="/candidates", tags=["candidates"])


def _now() -> datetime:
    return datetime.now(UTC)


def _oid(document_id: str) -> ObjectId:
    try:
        return ObjectId(document_id)
    except InvalidId:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "candidate not found")


def _to_list_item(
    doc: dict, mask: bool = False, converter: str | None = None
) -> CandidateListItem:
    return CandidateListItem(
        id=str(doc["_id"]),
        document_id=str(doc["document_id"]),
        full_name=doc.get("full_name"),
        email=mask_email(doc.get("email")) if mask else doc.get("email"),
        location=doc.get("location"),
        skills=doc.get("skills", []),
        experiences=[Experience.model_validate(e) for e in doc.get("experiences", [])],
        extraction_model=doc.get("extraction_model"),
        converter=converter,
        favorite=doc.get("favorite", False),
        duplicate_of=doc.get("duplicate_of"),
        quality_score=(doc.get("quality") or {}).get("score"),
    )


_ACCENTS = {
    "a": "aàâä",
    "c": "cç",
    "e": "eéèêë",
    "i": "iîï",
    "n": "nñ",
    "o": "oôö",
    "u": "uùûü",
    "y": "yÿ",
}
# Fold an accented query letter to its base, so "Fès" and "Fes" build the same pattern.
_UNACCENT = str.maketrans(
    {accented: base for base, chars in _ACCENTS.items() for accented in chars[1:]}
)


def _rx(value: str) -> re.Pattern[str]:
    """Case- and accent-insensitive partial match: a CV stores "Fes" where RH types "Fès"."""
    parts = []
    for char in value.strip().lower():
        base = char.translate(_UNACCENT)
        parts.append(f"[{_ACCENTS[base]}]" if base in _ACCENTS else re.escape(char))
    return re.compile("".join(parts), re.IGNORECASE)


def _filter_query(
    *,
    q: str | None,
    name: str | None,
    email: str | None,
    phone: str | None,
    skills: list[str] | None,
    company: str | None,
    role: str | None,
    school: str | None,
    degree: str | None,
    language: str | None,
    certification: str | None,
    city: str | None,
    country: str | None,
    summary: str | None,
    source_language: str | None,
    extraction_model: str | None,
    judgment: str | None,
    notes: str | None,
    min_rating: int | None,
    max_rating: int | None,
    min_quality: int | None,
    max_quality: int | None,
    imported_from: date | None,
    imported_to: date | None,
    favorite: bool | None,
    archived: bool | None,
    include_email: bool = True,
) -> dict:
    """One AND-ed clause per criterion; every text match is case-insensitive and partial."""
    clauses: list[dict] = []
    if q and q.strip():
        pattern = _rx(q)
        fields = [{"full_name": pattern}, {"skills": pattern},
                  {"experiences.title": pattern}, {"experiences.company": pattern}]
        if include_email:
            fields.append({"email": pattern})
        clauses.append({"$or": fields})
    if name:
        clauses.append({"full_name": _rx(name)})
    if email:
        clauses.append({"email": _rx(email)})
    if phone:
        clauses.append({"phone": _rx(phone)})
    if skills:
        # Must-have skills: the CV has to match every one of them.
        clauses.append({"skills": {"$all": [_rx(skill) for skill in skills]}})
    if company:
        clauses.append({"experiences.company": _rx(company)})
    if role:
        clauses.append({"experiences.title": _rx(role)})
    if school:
        clauses.append({"education.institution": _rx(school)})
    if degree:
        pattern = _rx(degree)
        clauses.append({"$or": [{"education.degree": pattern}, {"education.field": pattern}]})
    if language:
        clauses.append({"languages.language": _rx(language)})
    if certification:
        pattern = _rx(certification)
        clauses.append(
            {"$or": [{"certifications.name": pattern}, {"certifications.issuer": pattern}]}
        )
    if city:
        pattern = _rx(city)
        clauses.append({"$or": [{"city": pattern}, {"location": pattern}]})
    if country:
        # Search the canonical spelling, or "Maroc" would miss every record stored as "Morocco".
        pattern = _rx(canonical_country(country))
        clauses.append({"$or": [{"country": pattern}, {"location": pattern}]})
    if summary:
        clauses.append({"summary": _rx(summary)})
    if source_language:
        clauses.append({"source_language": source_language.strip().lower()})
    if extraction_model:
        clauses.append({"extraction_model": _rx(extraction_model)})
    if judgment:
        clauses.append({"rh_judgment": _rx(judgment)})
    if notes:
        clauses.append({"felt_experience": _rx(notes)})
    if min_rating is not None:
        clauses.append({"rh_rating": {"$gte": min_rating}})
    if max_rating is not None:
        clauses.append({"rh_rating": {"$lte": max_rating}})
    if min_quality is not None:
        clauses.append({"quality.score": {"$gte": min_quality}})
    if max_quality is not None:
        clauses.append({"quality.score": {"$lte": max_quality}})
    if imported_from:
        clauses.append(
            {"created_at": {"$gte": datetime.combine(imported_from, time.min, tzinfo=UTC)}}
        )
    if imported_to:
        clauses.append(
            {
                "created_at": {
                    "$lt": datetime.combine(imported_to + timedelta(days=1), time.min, tzinfo=UTC)
                }
            }
        )
    if favorite is not None:
        clauses.append({"favorite": favorite})

    query: dict = {"archived": True} if archived else {"archived": {"$ne": True}}
    if clauses:
        query["$and"] = clauses
    return query


@router.post("/chat", dependencies=[Depends(require_permissions("ai_search"))])
async def chat(payload: ChatRequest, request: Request) -> dict:
    """Converse about a search: generate filters, execute search, summarize results."""
    if not config.LLM_ENABLED:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "natural-language search needs an LLM: set LLM_ENABLED=true",
        )
    try:
        reply, filters = await chat_search(
            [message.model_dump() for message in payload.messages], payload.filters
        )
    except Exception as exc:  # the provider error already carries the status and body
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(exc)[:300])

    # Mask PII filters if user lacks permission
    masked = "view_pii" not in request.state.permissions
    if masked:
        filters = {key: value for key, value in filters.items() if key not in {"email", "phone"}}

    # Execute the search - extract each filter explicitly for _filter_query
    query = _filter_query(
        q=filters.get("q"),
        name=filters.get("name"),
        email=filters.get("email"),
        phone=filters.get("phone"),
        skills=filters.get("skills"),
        company=filters.get("company"),
        role=filters.get("role"),
        school=filters.get("school"),
        degree=filters.get("degree"),
        language=filters.get("language"),
        certification=filters.get("certification"),
        city=filters.get("city"),
        country=filters.get("country"),
        summary=filters.get("summary"),
        source_language=filters.get("source_language"),
        extraction_model=filters.get("extraction_model"),
        judgment=filters.get("judgment"),
        notes=filters.get("notes"),
        min_rating=filters.get("min_rating"),
        max_rating=filters.get("max_rating"),
        min_quality=filters.get("min_quality"),
        max_quality=filters.get("max_quality"),
        imported_from=filters.get("imported_from"),
        imported_to=filters.get("imported_to"),
        favorite=filters.get("favorite"),
        archived=filters.get("archived"),
        include_email=not masked,
    )
    db = get_db()
    col = db.candidates
    total = await col.count_documents(query)
    docs = await (
        col.find(query)
        .sort("created_at", -1)
        .limit(20)  # cap for summarization
        .to_list(length=20)
    )

    # Get converters for extraction icons
    converters = {
        doc["_id"]: doc.get("converter")
        for doc in await db.documents.find(
            {"_id": {"$in": [doc["document_id"] for doc in docs]}}, {"converter": 1}
        ).to_list(length=None)
    }

    candidates = [
        _to_list_item(doc, mask=masked, converter=converters.get(doc["document_id"]))
        for doc in docs
    ]

    # Summarize results with LLM
    user_query = payload.messages[-1].content if payload.messages else ""
    summary = await summarize_results(
        [c.model_dump() for c in candidates], user_query, filters
    )

    return {
        "reply": reply,
        "filters": filters,
        "candidates": [c.model_dump() for c in candidates],
        "summary": summary,
        "total": total,
    }


@router.get("", response_model=CandidateListResponse)
async def list_candidates(
    request: Request,
    q: str | None = Query(default=None),
    name: str | None = Query(default=None),
    email: str | None = Query(default=None),
    phone: str | None = Query(default=None),
    skills: list[str] | None = Query(default=None),
    company: str | None = Query(default=None),
    role: str | None = Query(default=None),
    school: str | None = Query(default=None),
    degree: str | None = Query(default=None),
    language: str | None = Query(default=None),
    certification: str | None = Query(default=None),
    city: str | None = Query(default=None),
    country: str | None = Query(default=None),
    summary: str | None = Query(default=None),
    source_language: str | None = Query(default=None),
    extraction_model: str | None = Query(default=None),
    judgment: str | None = Query(default=None),
    notes: str | None = Query(default=None),
    min_rating: int | None = Query(default=None, ge=0, le=10),
    max_rating: int | None = Query(default=None, ge=0, le=10),
    min_quality: int | None = Query(default=None, ge=0, le=10),
    max_quality: int | None = Query(default=None, ge=0, le=10),
    imported_from: date | None = Query(default=None),
    imported_to: date | None = Query(default=None),
    favorite: bool | None = Query(default=None),
    archived: bool | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=5, ge=1, le=100),
) -> CandidateListResponse:
    masked = "view_pii" not in request.state.permissions
    if masked and (email or phone):
        # Masked output is pointless if the filter answers "does this address exist?".
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Contact filters need the personal-data permission")
    if archived and "view_archived" not in request.state.permissions:
        # Soft-deleted records stay in Mongo; only roles trusted with them may list them.
        raise HTTPException(
            status.HTTP_403_FORBIDDEN, "Archived candidates need the archived permission"
        )
    query = _filter_query(
        q=q,
        name=name,
        email=email,
        phone=phone,
        skills=skills,
        company=company,
        role=role,
        school=school,
        degree=degree,
        language=language,
        certification=certification,
        city=city,
        country=country,
        summary=summary,
        source_language=source_language,
        extraction_model=extraction_model,
        judgment=judgment,
        notes=notes,
        min_rating=min_rating,
        max_rating=max_rating,
        min_quality=min_quality,
        max_quality=max_quality,
        imported_from=imported_from,
        imported_to=imported_to,
        favorite=favorite,
        archived=archived,
        include_email=not masked,
    )
    db = get_db()
    col = db.candidates
    total = await col.count_documents(query)
    docs = await (
        col.find(query)
        .sort("created_at", -1)
        .skip((page - 1) * page_size)
        .limit(page_size)
        .to_list(length=page_size)
    )
    # The text source lives on `documents`; one extra query for the whole page keeps the list cheap.
    converters = {
        doc["_id"]: doc.get("converter")
        for doc in await db.documents.find(
            {"_id": {"$in": [doc["document_id"] for doc in docs]}}, {"converter": 1}
        ).to_list(length=None)
    }
    return CandidateListResponse(
        items=[
            _to_list_item(
                doc, mask=masked, converter=converters.get(doc["document_id"])
            )
            for doc in docs
        ],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.get("/{document_id}/profile")
async def get_candidate_profile(document_id: str, request: Request) -> dict:
    oid = _oid(document_id)
    db = get_db()
    doc = await db.candidate_profiles.find_one(
        {"document_id": oid, "archived": {"$ne": True}}
    )
    if doc is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "profile not found")
    candidate = await db.candidates.find_one({"document_id": oid, "archived": {"$ne": True}}) or {}
    contact = doc.get("contact") or {}
    masked = "view_pii" not in request.state.permissions
    work_experience = doc.get("work_experience", [])
    summary = doc.get("summary")
    if masked:
        # Structured masking is useless if the CV text repeats the email or phone.
        summary = scrub_text(summary)
        work_experience = [
            {
                **job,
                "responsibilities": [
                    scrub_text(item) for item in job.get("responsibilities") or []
                ],
            }
            for job in work_experience
        ]
    # Phone and date of birth stay out of the API; the UI needs only the normalized profile view.
    return {
        "document_id": str(doc["document_id"]),
        "full_name": doc.get("full_name"),
        "first_name": doc.get("first_name"),
        "last_name": doc.get("last_name"),
        "contact": {
            "email": mask_email(contact.get("email")) if masked else contact.get("email"),
            "location": contact.get("location"),
        },
        "work_experience": work_experience,
        "skills": doc.get("skills", []),
        "summary": summary,
        "links": doc.get("links", []),
        "education": doc.get("education", []),
        "certifications": doc.get("certifications", []),
        "languages": doc.get("languages", []),
        "metadata": doc.get("metadata", {}),
        # The AI quality read was produced by the same extraction call and lives on candidates.
        "quality": candidate.get("quality"),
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


@router.put("/{document_id}/profile", dependencies=[Depends(require_permissions("edit"))])
async def update_candidate_profile(document_id: str, update: ProfileUpdate, request: Request) -> dict:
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
    dedupe = await duplicate_marker(db, oid, merged.email, merged.phone)
    await db.candidates.update_one(
        {"_id": candidate["_id"]},
        {"$set": {**merged.model_dump(mode="json"), "updated_at": now, **dedupe}},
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
    return await get_candidate_profile(document_id, request)


@router.patch("/{document_id}/favorite", dependencies=[Depends(require_permissions("edit"))])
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


@router.patch("/{document_id}/feedback", dependencies=[Depends(require_permissions("edit"))])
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


def _erase_files(doc: dict | None) -> None:
    """Hard remove every copy of the PDF/markdown; archive moved them, so check archive too."""
    if doc is None:
        return
    paths: list[Path] = []
    for key in ("storage_ref", "md_backup_ref", "md_storage_ref"):
        if doc.get(key):
            paths.append(Path(doc[key]))
    sha = doc.get("sha256")
    if sha:
        paths += [
            Path(config.UPLOAD_DIR) / f"{sha}.pdf",
            Path(config.MD_BACKUP_DIR) / f"{sha}.md",
            Path(config.ARCHIVE_DIR) / f"{sha}.pdf",
            Path(config.ARCHIVE_DIR) / f"{sha}.md",
        ]
    for path in paths:
        path.unlink(missing_ok=True)


@router.post("/{document_id}/reextract", dependencies=[Depends(require_permissions("edit"))])
async def reextract_candidate(document_id: str) -> dict:
    """Queue a fresh conversion+extraction from the stored PDF.

    RH feedback (favorite, note, rating) lives outside `CVProfile` and survives; edits made through
    `PUT /profile` are replaced, which is what the UI warns about. The work runs in the worker, never
    in this handler.
    """
    oid = _oid(document_id)
    db = get_db()
    doc = await db.documents.find_one({"_id": oid, "archived": {"$ne": True}})
    if doc is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "candidate not found")
    if doc.get("status") in {DocumentStatus.queued.value, DocumentStatus.converting.value}:
        raise HTTPException(status.HTTP_409_CONFLICT, "document is already queued")
    now = _now()
    await db.documents.update_one(
        {"_id": oid},
        {
            "$set": {
                "status": DocumentStatus.queued.value,
                "reextract": True,
                "error": None,
                "updated_at": now,
            }
        },
    )
    await record(
        db,
        {**doc, "steps": doc.get("steps") or {}},
        "queued",
        "done",
        pipeline="api",
        at=now,
        reason="reextract",
    )
    return {"document_id": document_id, "status": DocumentStatus.queued.value}


@router.delete("/{document_id}", dependencies=[Depends(require_permissions("edit"))])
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


@router.delete("/{document_id}/erase", dependencies=[Depends(require_permissions("erase"))])
async def erase_candidate(document_id: str) -> dict:
    """Hard delete, including archived records: nothing keeps the CV text afterwards.

    Archive is reversible and keeps the files; erasure is the GDPR path and is not.
    """
    oid = _oid(document_id)
    db = get_db()
    doc = await db.documents.find_one({"_id": oid})
    candidate = await db.candidates.find_one({"document_id": oid})
    if doc is None and candidate is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "candidate not found")
    await asyncio.to_thread(_erase_files, doc)
    await db.candidates.delete_many({"document_id": oid})
    await db.candidate_profiles.delete_many({"document_id": oid})
    await db.workflow_logs.delete_many({"document_id": oid})
    await db.documents.delete_one({"_id": oid})
    return {"document_id": document_id, "erased": True}
