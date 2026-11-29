import hashlib
from datetime import UTC, datetime

from bson import ObjectId
from bson.errors import InvalidId
from fastapi import APIRouter, HTTPException, UploadFile, status

from app import config
from app.db import get_db
from app.models import DocumentResponse, DocumentStatus
from app.workflow_log import record

router = APIRouter(prefix="/documents", tags=["documents"])

PDF_MAGIC = b"%PDF-"


def _now() -> datetime:
    return datetime.now(UTC)


def _to_response(doc: dict) -> DocumentResponse:
    return DocumentResponse(
        id=str(doc["_id"]),
        status=doc["status"],
        original_filename=doc.get("original_filename"),
        error=doc.get("error"),
        tokens_used=doc.get("tokens_used", 0),
    )


@router.post("", status_code=status.HTTP_202_ACCEPTED, response_model=DocumentResponse)
async def upload_document(file: UploadFile) -> DocumentResponse:
    data = await file.read(config.MAX_UPLOAD_BYTES + 1)
    if len(data) > config.MAX_UPLOAD_BYTES:
        raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE, "file too large")
    # Trust magic bytes, not the client's filename or content-type.
    if not data.startswith(PDF_MAGIC):
        raise HTTPException(status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, "only PDF files are accepted")

    sha256 = hashlib.sha256(data).hexdigest()
    db = get_db()
    existing = await db.documents.find_one({"sha256": sha256})
    if existing is not None:
        return _to_response(existing)

    config.UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    path = config.UPLOAD_DIR / f"{sha256}.pdf"
    path.write_bytes(data)

    now = _now()
    doc = {
        "sha256": sha256,
        "original_filename": file.filename,
        "content_type": "application/pdf",
        "size_bytes": len(data),
        "storage_ref": str(path),
        "status": DocumentStatus.queued.value,
        "attempts": 0,
        "error": None,
        "converter": None,
        "markdown": None,
        "claimed_at": None,
        "created_at": now,
        "updated_at": now,
    }
    result = await db.documents.insert_one(doc)
    doc["_id"] = result.inserted_id
    await record(db, doc, "queued", "done", pipeline="api", at=now)
    return _to_response(doc)


@router.get("/{document_id}", response_model=DocumentResponse)
async def get_document(document_id: str) -> DocumentResponse:
    try:
        oid = ObjectId(document_id)
    except (InvalidId, TypeError):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "document not found")
    doc = await get_db().documents.find_one({"_id": oid})
    if doc is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "document not found")
    return _to_response(doc)
