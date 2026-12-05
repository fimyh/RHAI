"""Extract candidate profiles from converted documents and store them in MongoDB.

    uv run python -m scripts.extract_candidates                  # manual: one pass
    uv run python -m scripts.extract_candidates --interval 300   # scheduled: every 300s
    uv run python -m scripts.extract_candidates --force          # refresh existing candidates in place
"""

import argparse
import asyncio
from datetime import UTC, datetime
from pathlib import Path

from app.db import close, ensure_indexes, get_db
from app.dedupe import duplicate_marker
from app.extraction import build_extractor, clean_profile
from app.md_backup import save_markdown_backup
from app.models import DocumentStatus
from app.profiles import build_candidate_profile
from app.workflow_log import record, sync


def _now() -> datetime:
    return datetime.now(UTC)


def _step(status: str, **extra) -> dict:
    return {"status": status, "at": _now(), **extra}


async def _finish(
    db, doc, status, steps, *, pipeline: str = "backfill", error=None, **extra
) -> None:
    now = _now()
    await db.documents.update_one(
        {"_id": doc["_id"]},
        {
            "$set": {
                "status": status.value,
                "steps": steps,
                "error": error,
                "updated_at": now,
                **extra,
            }
        },
    )
    await sync(
        db,
        {**doc, "steps": steps, "error": error, "updated_at": now, **extra},
        pipeline=pipeline,
        final_status=status,
        started_at=doc.get("claimed_at"),
    )


async def process_one(
    db, doc: dict, extractor, *, refresh: bool = False, pipeline: str = "backfill"
) -> tuple[str, dict]:
    """Extract one document's markdown into a candidate, recording step status."""
    steps = doc.get("steps", {}) or {}
    existing, existing_profile = await asyncio.gather(
        db.candidates.find_one({"document_id": doc["_id"]}),
        db.candidate_profiles.find_one({"document_id": doc["_id"]}),
    )

    if existing is not None and existing_profile is not None and not refresh:
        steps["extract"] = _step("skipped", reason="candidate already exists")
        await _finish(db, doc, DocumentStatus.done, steps, pipeline=pipeline)
        return "skipped", steps

    # Any stored record means the document already has a usable result.
    has_existing = existing is not None or existing_profile is not None

    markdown = doc.get("markdown") or ""
    if not markdown.strip():
        steps["extract"] = _step("skipped", reason="no text to extract")
        await _finish(db, doc, DocumentStatus.needs_ocr, steps, pipeline=pipeline)
        return "skipped", steps

    backup_ref = None
    existing_backup = doc.get("md_backup_ref")
    if existing_backup and Path(existing_backup).is_file():
        # The worker already backed this up; avoid a second blocking write.
        backup_ref = Path(existing_backup)
        steps["md_backup_saved"] = _step("done", path=str(backup_ref))
    else:
        try:
            backup_ref = await asyncio.to_thread(save_markdown_backup, doc, markdown)
            steps["md_backup_saved"] = _step("done", path=str(backup_ref))
        except Exception as exc:  # noqa: BLE001 - the backup is best-effort
            steps["md_backup_saved"] = _step("failed", error=type(exc).__name__)
    backup_extra = {"md_backup_ref": str(backup_ref)} if backup_ref else {}

    try:
        profile = clean_profile(await extractor.extract(markdown))
    except Exception as exc:
        error = f"extraction failed: {type(exc).__name__}"
        steps["extract"] = _step("failed", error=error)
        # Never turn a document that already has a usable result into `failed`.
        status = DocumentStatus.done if has_existing else DocumentStatus.failed
        await _finish(db, doc, status, steps, pipeline=pipeline, error=error, **backup_extra)
        return "failed", steps
    steps["extract"] = _step("done")
    if refresh and existing is not None and getattr(extractor, "used_fallback", False):
        # A transient LLM error must not replace a real extraction with an offline shell: on a
        # table CV the offline parser yields 0 skills, and --force would make the corpus worse.
        steps["extract"] = _step("skipped", reason="llm failed; kept the stored extraction")
        await _finish(db, doc, DocumentStatus.done, steps, pipeline=pipeline, **backup_extra)
        return "skipped", steps
    tokens_used = getattr(extractor, "tokens_used", 0)

    now = _now()
    dedupe = await duplicate_marker(db, doc["_id"], profile.email, profile.phone)
    fields = {
        **profile.model_dump(mode="json"),
        "extraction_model": extractor.model,
        "prompt_version": extractor.prompt_version,
        "updated_at": now,
        **dedupe,
    }
    try:
        if existing is not None:
            # Update in place: _id, document_id and created_at are preserved.
            await db.candidates.update_one({"_id": existing["_id"]}, {"$set": fields})
        else:
            await db.candidates.insert_one(
                {"document_id": doc["_id"], "created_at": now, **fields}
            )
    except Exception as exc:
        error = f"candidate save failed: {type(exc).__name__}"
        steps["candidate_saved"] = _step("failed", error=error)
        status = DocumentStatus.done if has_existing else DocumentStatus.failed
        await _finish(db, doc, status, steps, pipeline=pipeline, error=error, **backup_extra)
        return "failed", steps
    steps["candidate_saved"] = _step("updated" if existing is not None else "done")

    profile_fields = build_candidate_profile(
        profile,
        extraction_model=extractor.model,
        prompt_version=extractor.prompt_version,
        imported_at=now,
    )
    profile_fields.update({"sha256": doc.get("sha256"), "updated_at": now})
    try:
        if existing_profile is not None:
            await db.candidate_profiles.update_one(
                {"_id": existing_profile["_id"]}, {"$set": profile_fields}
            )
            steps["profile_saved"] = _step("updated")
        else:
            await db.candidate_profiles.insert_one(
                {"document_id": doc["_id"], "created_at": now, **profile_fields}
            )
            steps["profile_saved"] = _step("done")
    except Exception as exc:
        error = f"profile save failed: {type(exc).__name__}"
        steps["profile_saved"] = _step("failed", error=error)
        status = (
            DocumentStatus.done
            if refresh and existing_profile is not None
            else DocumentStatus.failed
        )
        await _finish(db, doc, status, steps, pipeline=pipeline, error=error, **backup_extra)
        return "failed", steps

    await _finish(
        db,
        doc,
        DocumentStatus.done,
        steps,
        pipeline=pipeline,
        extraction_model=extractor.model,
        prompt_version=extractor.prompt_version,
        tokens_used=tokens_used,
        **backup_extra,
    )
    return "done", steps


async def _run_pass(db, extractor, *, refresh: bool = False) -> None:
    counts = {"done": 0, "skipped": 0, "failed": 0}
    status = DocumentStatus.done if refresh else DocumentStatus.converted
    seen: set = set()
    while True:
        query: dict = {"status": status.value, "archived": {"$ne": True}}
        if seen:
            # Refreshed docs stay `done`, so exclude the ones already handled.
            query["_id"] = {"$nin": list(seen)}
        doc = await db.documents.find_one(query)
        if doc is None:
            break
        seen.add(doc["_id"])
        now = _now()
        await db.documents.update_one(
            {"_id": doc["_id"]},
            {
                "$set": {
                    "status": DocumentStatus.extracting.value,
                    "claimed_at": now,
                    "updated_at": now,
                }
            },
        )
        await record(
            db,
            doc,
            "extracting",
            "done",
            pipeline="backfill",
            at=now,
            started_at=doc.get("claimed_at"),
        )
        doc = {**doc, "claimed_at": now, "updated_at": now}
        try:
            outcome, steps = await process_one(db, doc, extractor, refresh=refresh)
        except Exception as exc:  # keep one bad document from stopping the pass
            error = f"unexpected error: {type(exc).__name__}"
            outcome = "failed"
            steps = (doc.get("steps", {}) or {}) | {"extract": _step("failed", error=error)}
            await _finish(
                db, doc, DocumentStatus.done if refresh else DocumentStatus.failed, steps, error=error
            )
        counts[outcome] += 1
        detail = " ".join(f"{name}={info['status']}" for name, info in steps.items())
        print(f"[{doc['_id']}]: {detail} -> {outcome}")

    print(f"done: {counts['done']} done, {counts['skipped']} skipped, {counts['failed']} failed")


async def main(interval: int | None = None, *, refresh: bool = False) -> None:
    await ensure_indexes()
    db = get_db()
    extractor = build_extractor()
    try:
        while True:
            await _run_pass(db, extractor, refresh=refresh)
            if interval is None:
                break
            print(f"waiting {interval}s until next pass (Ctrl+C to stop)")
            await asyncio.sleep(interval)
    finally:
        await close()
        if hasattr(extractor, "aclose"):
            await extractor.aclose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--interval",
        type=int,
        metavar="SECONDS",
        help="repeat every SECONDS instead of running once (scheduled mode)",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="re-extract done documents and update their candidate in place",
    )
    args = parser.parse_args()
    asyncio.run(main(interval=args.interval, refresh=args.force))
