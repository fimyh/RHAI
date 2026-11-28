"""Append-only workflow step log used for status timelines and metrics."""

from datetime import UTC, datetime

from app.models import DocumentStatus


def _now() -> datetime:
    return datetime.now(UTC)


def _aware(value: datetime | None) -> datetime | None:
    # Mongo returns naive datetimes; everything written here is UTC-aware.
    return value if value is None or value.tzinfo is not None else value.replace(tzinfo=UTC)


_EPOCH = datetime.min.replace(tzinfo=UTC)


async def _insert_once(db, event: dict) -> None:
    query = {
        "document_id": event["document_id"],
        "pipeline": event["pipeline"],
        "step": event["step"],
        "at": event["at"],
    }
    if await db.workflow_logs.find_one(query) is None:
        await db.workflow_logs.insert_one(event)


async def record(
    db,
    doc: dict,
    step: str,
    status: str,
    *,
    pipeline: str,
    at: datetime | None = None,
    started_at: datetime | None = None,
    **extra,
) -> None:
    """Store one workflow event. `started_at` supplies duration_ms when known."""
    at = _aware(at) or _now()
    started_at = _aware(started_at)
    duration_ms = (
        int((at - started_at).total_seconds() * 1000)
        if started_at is not None and at >= started_at
        else None
    )
    await _insert_once(
        db,
        {
            "document_id": doc["_id"],
            "sha256": doc.get("sha256"),
            "pipeline": pipeline,
            "step": step,
            "status": status,
            "at": at,
            "duration_ms": duration_ms,
            "attempt": doc.get("attempts"),
            **extra,
        },
    )


async def sync(
    db,
    doc: dict,
    *,
    pipeline: str,
    final_status: DocumentStatus | None = None,
    started_at: datetime | None = None,
) -> None:
    """Mirror `documents.steps` into the log, adding one final status event."""
    steps = doc.get("steps") or {}
    previous_at = _aware(started_at)
    for step in sorted(steps, key=lambda name: _aware(steps[name].get("at")) or _EPOCH):
        info = steps[step]
        at = _aware(info.get("at")) or _now()
        await record(
            db,
            doc,
            step,
            info["status"],
            pipeline=pipeline,
            at=at,
            started_at=previous_at,
            error=info.get("error"),
            path=info.get("path"),
            reason=info.get("reason"),
        )
        if previous_at is None or at >= previous_at:
            previous_at = at

    if final_status is not None:
        await record(
            db,
            doc,
            "status",
            final_status.value,
            pipeline=pipeline,
            at=_aware(doc.get("updated_at")) or _now(),
            started_at=previous_at,
            error=doc.get("error"),
        )
