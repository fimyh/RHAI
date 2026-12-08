import hashlib
from datetime import UTC, datetime, timedelta
from pathlib import Path

from bson import ObjectId
from bson.errors import InvalidId
from fastapi import APIRouter, Depends, HTTPException, Request, Response, UploadFile, status
from fastapi.responses import FileResponse

from app import config
from app.auth import require_permissions
from app.db import get_db
from app.models import DocumentResponse, DocumentStatus
from app.workflow_log import record

router = APIRouter(prefix="/documents", tags=["documents"])

PDF_MAGIC = b"%PDF-"


def _now() -> datetime:
    return datetime.now(UTC)


def _to_response(doc: dict, mask: bool = False) -> DocumentResponse:
    # Mongo returns naive datetimes; steps carry UTC, so re-stamp them for the client.
    steps = {}
    for name, info in (doc.get("steps") or {}).items():
        if isinstance(info, dict):
            at = info.get("at")
            if isinstance(at, datetime) and at.tzinfo is None:
                info = {**info, "at": at.replace(tzinfo=UTC)}
        steps[name] = info
    return DocumentResponse(
        id=str(doc["_id"]),
        status=doc["status"],
        # The filename often carries the candidate's name, so guests get no name at all.
        original_filename=None if mask else doc.get("original_filename"),
        error=doc.get("error"),
        tokens_used=doc.get("tokens_used", 0),
        retention_until=doc.get("retention_until"),
        converter=doc.get("converter"),
        steps=steps,
    )


@router.post(
    "",
    status_code=status.HTTP_202_ACCEPTED,
    response_model=DocumentResponse,
    dependencies=[Depends(require_permissions("upload"))],
)
async def upload_document(file: UploadFile, response: Response) -> DocumentResponse:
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
        # 200 (not 202) tells the client this PDF was already ingested; the UI warns on it.
        response.status_code = status.HTTP_200_OK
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
        "retention_until": now + timedelta(days=config.RETENTION_DAYS),
    }
    result = await db.documents.insert_one(doc)
    doc["_id"] = result.inserted_id
    await record(db, doc, "queued", "done", pipeline="api", at=now)
    return _to_response(doc)


@router.get("", response_model=list[DocumentResponse])
async def list_documents(request: Request) -> list[DocumentResponse]:
    # shortcut: newest 100 only; add pagination if the corpus grows.
    docs = await (
        get_db()
        .documents.find({"archived": {"$ne": True}})
        .sort("created_at", -1)
        .limit(100)
        .to_list(length=100)
    )
    mask = "view_pii" not in request.state.permissions
    return [_to_response(doc, mask=mask) for doc in docs]


@router.get("/{document_id}", response_model=DocumentResponse)
async def get_document(document_id: str, request: Request) -> DocumentResponse:
    try:
        oid = ObjectId(document_id)
    except (InvalidId, TypeError):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "document not found")
    doc = await get_db().documents.find_one({"_id": oid})
    if doc is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "document not found")
    return _to_response(doc, mask="view_pii" not in request.state.permissions)


@router.get("/{document_id}/download", dependencies=[Depends(require_permissions("view_pii"))])
async def download_document(document_id: str) -> FileResponse:
    try:
        oid = ObjectId(document_id)
    except (InvalidId, TypeError):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "document not found")
    doc = await get_db().documents.find_one({"_id": oid})
    if doc is None or doc.get("archived"):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "document not found")
    path = Path(doc.get("storage_ref") or "")
    if not path.is_file():
        raise HTTPException(status.HTTP_404_NOT_FOUND, "PDF file not found")
    filename = Path(doc.get("original_filename") or "cv.pdf").name
    return FileResponse(path, filename=filename, media_type="application/pdf")
