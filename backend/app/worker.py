"""Document worker: claims queued documents, converts them, stores the markdown,
then extracts a candidate and finishes the job.

Run as its own process, not inside the API:

    uv run python -m app.worker
"""

import asyncio
import logging
from datetime import UTC, datetime, timedelta
from pathlib import Path

from pymongo import ReturnDocument

from app.converter import MarkItDownConverter, looks_scanned
from app.db import ensure_indexes, get_db
from app.extraction import build_extractor
from app.md_backup import save_markdown_backup
from app.models import DocumentStatus
from app.ocr import build_ocr
from app.workflow_log import record, sync
from scripts.extract_candidates import process_one as extract_one

log = logging.getLogger("worker")

IDLE_SLEEP_SECONDS = 1.0
STALE_AFTER = timedelta(minutes=10)
SWEEP_INTERVAL_SECONDS = 60.0
# A crash mid-conversion is retried; a document that kills the worker 3 times becomes `failed`
# instead of looping forever. `attempts` is incremented on every claim.
MAX_ATTEMPTS = 3

converter = MarkItDownConverter()
ocr = build_ocr()
extractor = build_extractor()


def _now() -> datetime:
    return datetime.now(UTC)


async def requeue_stale(db) -> int:
    """A crash mid-conversion would otherwise leave the document stuck in `converting`.

    Past `MAX_ATTEMPTS` the document is marked `failed` instead of requeued: a poison PDF that
    kills the worker on every attempt must not starve the queue.
    """
    now = _now()
    stale = {
        "status": DocumentStatus.converting.value,
        "claimed_at": {"$lt": now - STALE_AFTER},
    }
    # Run this first: those documents leave `converting`, so the requeue below cannot see them.
    dead = await db.documents.update_many(
        {**stale, "attempts": {"$gte": MAX_ATTEMPTS}},
        {
            "$set": {
                "status": DocumentStatus.failed.value,
                "error": f"max attempts reached ({MAX_ATTEMPTS})",
                "updated_at": now,
            }
        },
    )
    if dead.modified_count:
        log.warning("%d document(s) failed after %d attempts", dead.modified_count, MAX_ATTEMPTS)
    result = await db.documents.update_many(
        stale,
        {"$set": {"status": DocumentStatus.queued.value}},
    )
    return result.modified_count


async def claim_one(db) -> dict | None:
    now = _now()
    claimed = await db.documents.find_one_and_update(
        {"status": DocumentStatus.queued.value, "archived": {"$ne": True}},
        {
            "$set": {
                "status": DocumentStatus.converting.value,
                "claimed_at": now,
                "updated_at": now,
            },
            "$inc": {"attempts": 1},
        },
        sort=[("created_at", 1)],
        return_document=ReturnDocument.AFTER,
    )
    if claimed is not None:
        await record(
            db,
            claimed,
            "converting",
            "done",
            pipeline="worker",
            at=now,
            started_at=claimed.get("created_at"),
        )
    return claimed


async def process(db, doc: dict) -> None:
    try:
        markdown = await asyncio.to_thread(converter.to_markdown, Path(doc["storage_ref"]))
    except Exception as exc:  # noqa: BLE001 - any converter failure must land in `error`
        # shortcut: no retries; conversion errors are deterministic (corrupt/encrypted PDF).
        # Add backoff when a network step (LLM) joins this pipeline.
        log.warning("conversion failed for %s: %s", doc["_id"], exc)
        now = _now()
        error = f"conversion failed: {exc}"
        steps = dict(doc.get("steps") or {})
        steps["convert"] = {"status": "failed", "at": now, "error": error}
        await db.documents.update_one(
            {"_id": doc["_id"]},
            {
                "$set": {
                    "status": DocumentStatus.failed.value,
                    "error": error,
                    "steps": steps,
                    "updated_at": now,
                }
            },
        )
        await sync(
            db,
            {**doc, "steps": steps, "error": error, "updated_at": now},
            pipeline="worker",
            final_status=DocumentStatus.failed,
            started_at=doc.get("claimed_at"),
        )
        return

    steps = dict(doc.get("steps") or {})
    steps["convert"] = {"status": "done", "at": _now()}
    converter_name = "markitdown"
    if ocr is not None and looks_scanned(markdown):
        # Persist "running" first so the upload page can show OCR while it reads (seconds per page).
        steps["ocr"] = {"status": "running", "at": _now()}
        await db.documents.update_one(
            {"_id": doc["_id"]}, {"$set": {"steps": steps, "updated_at": _now()}}
        )
        try:
            recovered = await asyncio.to_thread(ocr.to_markdown, Path(doc["storage_ref"]))
        except Exception as exc:  # noqa: BLE001 - OCR is a fallback; a failure still leaves needs_ocr
            log.warning("OCR failed for %s: %s", doc["_id"], exc)
            steps["ocr"] = {"status": "failed", "at": _now(), "error": type(exc).__name__}
        else:
            steps["ocr"] = {"status": "done", "at": _now(), "chars": len(recovered.strip())}
            if recovered.strip():
                markdown = recovered
                converter_name = "rapidocr"

    backup_ref = None
    try:
        backup_ref = await asyncio.to_thread(save_markdown_backup, doc, markdown)
        steps["md_backup_saved"] = {"status": "done", "at": _now(), "path": str(backup_ref)}
    except Exception as exc:  # noqa: BLE001 - a backup failure must not drop the job
        steps["md_backup_saved"] = {"status": "failed", "at": _now(), "error": type(exc).__name__}

    new_status = (
        DocumentStatus.needs_ocr if looks_scanned(markdown) else DocumentStatus.converted
    )
    now = _now()
    await db.documents.update_one(
        {"_id": doc["_id"]},
        {
            "$set": {
                "status": new_status.value,
                "markdown": markdown,
                "converter": converter_name,
                "md_backup_ref": str(backup_ref) if backup_ref else None,
                "steps": steps,
                "updated_at": now,
            }
        },
    )
    log.info("%s -> %s", doc["_id"], new_status.value)

    result_doc = {
        **doc,
        "markdown": markdown,
        "steps": steps,
        "md_backup_ref": str(backup_ref) if backup_ref else None,
        "updated_at": now,
    }
    await sync(
        db,
        result_doc,
        pipeline="worker",
        final_status=new_status,
        started_at=doc.get("claimed_at"),
    )

    if new_status == DocumentStatus.converted:
        refresh = bool(doc.get("reextract"))
        outcome, _ = await extract_one(
            db, result_doc, extractor, refresh=refresh, pipeline="worker"
        )
        if refresh:
            # Cleared even when the extraction failed: a retry must not refresh every later run.
            await db.documents.update_one({"_id": doc["_id"]}, {"$set": {"reextract": False}})
        log.info("%s extraction -> %s", doc["_id"], outcome)


async def run() -> None:
    db = get_db()
    await ensure_indexes()
    loop = asyncio.get_running_loop()
    last_sweep = loop.time() - SWEEP_INTERVAL_SECONDS  # sweep on the first pass too

    while True:
        if loop.time() - last_sweep >= SWEEP_INTERVAL_SECONDS:
            requeued = await requeue_stale(db)
            if requeued:
                log.warning("requeued %d stale document(s)", requeued)
            last_sweep = loop.time()

        doc = await claim_one(db)
        if doc is None:
            await asyncio.sleep(IDLE_SLEEP_SECONDS)
            continue
        await process(db, doc)


async def _run_with_cleanup() -> None:
    try:
        await run()
    finally:
        if hasattr(extractor, "aclose"):
            await extractor.aclose()


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    asyncio.run(_run_with_cleanup())


if __name__ == "__main__":
    main()
