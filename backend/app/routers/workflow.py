"""Read-only view over `workflow_logs`, which the pipeline writes but nothing served until now."""

from bson import ObjectId
from bson.errors import InvalidId
from fastapi import APIRouter, Depends, HTTPException, status

from app.auth import require_permissions
from app.db import get_db
from app.models import DocumentStatus

router = APIRouter(prefix="/workflow", tags=["workflow"])


def _to_log(doc: dict) -> dict:
    # `_id` stays out: these rows are identified by document + step, and ObjectId is not JSON.
    return {
        "document_id": str(doc.get("document_id")),
        "pipeline": doc.get("pipeline"),
        "step": doc.get("step"),
        "status": doc.get("status"),
        "at": doc.get("at"),
        "duration_ms": doc.get("duration_ms"),
        "attempt": doc.get("attempt"),
        "error": doc.get("error"),
        "reason": doc.get("reason"),
    }


@router.get("/logs", dependencies=[Depends(require_permissions("view_workflow"))])
async def list_logs(document_id: str | None = None, limit: int = 50) -> list[dict]:
    query: dict = {}
    if document_id is not None:
        try:
            query["document_id"] = ObjectId(document_id)
        except (InvalidId, TypeError):
            raise HTTPException(status.HTTP_404_NOT_FOUND, "document not found")
    # A document replayed by several pipelines is logged per pipeline; newest first.
    limit = max(1, min(limit, 500))
    docs = await (
        get_db().workflow_logs.find(query).sort("at", -1).limit(limit).to_list(length=limit)
    )
    return [_to_log(doc) for doc in docs]


@router.get("/stats")
async def workflow_stats() -> dict:
    db = get_db()
    by_status = {
        status.value: await db.documents.count_documents(
            {"status": status.value, "archived": {"$ne": True}}
        )
        for status in DocumentStatus
    }
    # shortcut: one pass over every log; aggregate in Mongo if the log outgrows a page.
    logs = await db.workflow_logs.find({}).to_list(length=None)
    durations: dict[str, list[int]] = {}
    failures = 0
    for log in logs:
        if log.get("status") == "failed":
            failures += 1
        ms = log.get("duration_ms")
        if isinstance(ms, int):
            durations.setdefault(log.get("step"), []).append(ms)

    return {
        "documents": {
            "total": sum(by_status.values()),
            "by_status": by_status,
        },
        "candidates": await db.candidates.count_documents({"archived": {"$ne": True}}),
        "events": len(logs),
        "failures": failures,
        "avg_duration_ms": {
            step: round(sum(values) / len(values)) for step, values in durations.items()
        },
    }
