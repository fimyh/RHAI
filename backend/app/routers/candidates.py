import re

from bson import ObjectId
from bson.errors import InvalidId
from fastapi import APIRouter, HTTPException, Query, status

from app.db import get_db
from app.models import CandidateListItem, CandidateListResponse, Experience

router = APIRouter(prefix="/candidates", tags=["candidates"])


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
    )


@router.get("", response_model=CandidateListResponse)
async def list_candidates(
    q: str | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=5, ge=1, le=100),
) -> CandidateListResponse:
    query: dict = {}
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
    try:
        oid = ObjectId(document_id)
    except InvalidId:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "profile not found")
    doc = await get_db().candidate_profiles.find_one({"document_id": oid})
    if doc is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "profile not found")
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
    }
