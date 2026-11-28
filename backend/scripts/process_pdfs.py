"""Batch-convert PDFs in data/uploads to Markdown and record progress in MongoDB.

    uv run python -m scripts.process_pdfs                  # manual: one pass
    uv run python -m scripts.process_pdfs --interval 300   # scheduled: every 300s
"""

import argparse
import asyncio
import hashlib
from datetime import UTC, datetime
from pathlib import Path

from app import config
from app.converter import MarkItDownConverter, looks_scanned
from app.db import close, ensure_indexes, get_db
from app.models import DocumentStatus
from app.workflow_log import sync

PDF_MAGIC = b"%PDF-"


def _now() -> datetime:
    return datetime.now(UTC)


def _step(status: str, **extra) -> dict:
    return {"status": status, "at": _now(), **extra}


async def _store(
    db,
    doc: dict | None,
    sha256: str,
    pdf: Path,
    size_bytes: int,
    markdown: str | None,
    md_path: Path,
    steps: dict,
    status: DocumentStatus,
    error: str | None,
) -> None:
    now = _now()
    fields = {
        "markdown": markdown,
        "md_storage_ref": str(md_path),
        "steps": steps,
        "status": status.value,
        "error": error,
        "converter": "markitdown",
        "updated_at": now,
    }
    if doc is None:
        stored = {
            "sha256": sha256,
            "original_filename": pdf.name,
            "content_type": "application/pdf",
            "size_bytes": size_bytes,
            "storage_ref": str(pdf),
            "attempts": 0,
            "claimed_at": None,
            "created_at": now,
            **fields,
        }
        result = await db.documents.insert_one(stored)
        stored["_id"] = result.inserted_id
    else:
        stored = {**doc, **fields}
        await db.documents.update_one({"_id": doc["_id"]}, {"$set": fields})
    await sync(db, stored, pipeline="batch", final_status=status)


async def process_one(db, converter, pdf: Path, md_dir: Path) -> tuple[str, dict]:
    """Convert one PDF, save its .md copy, and persist per-step status."""
    data = pdf.read_bytes()
    if not data.startswith(PDF_MAGIC):
        return "skipped", {"discovered": _step("skipped", reason="not a PDF")}

    sha256 = hashlib.sha256(data).hexdigest()
    md_path = md_dir / f"{sha256}.md"
    doc = await db.documents.find_one({"sha256": sha256})
    steps = {"discovered": _step("done")}

    already_stored = (
        doc is not None
        and doc.get("steps", {}).get("db_stored", {}).get("status") == "done"
        and md_path.exists()
    )
    if already_stored:
        return "skipped", steps | {
            "convert": _step("skipped", reason="already stored"),
            "md_saved": _step("skipped", reason="already saved"),
            "db_stored": _step("skipped", reason="already stored"),
        }

    markdown = doc.get("markdown") if doc else None
    if markdown is None:
        try:
            markdown = await asyncio.to_thread(converter.to_markdown, pdf)
        except Exception as exc:
            steps["convert"] = _step("failed", error=str(exc))
            await _store(
                db, doc, sha256, pdf, len(data), None, md_path, steps,
                DocumentStatus.failed, f"conversion failed: {exc}",
            )
            return "failed", steps
        steps["convert"] = _step("done")
    else:
        steps["convert"] = _step("skipped", reason="reused stored markdown")

    try:
        md_dir.mkdir(parents=True, exist_ok=True)
        tmp = md_path.with_suffix(".md.tmp")
        tmp.write_text(markdown, encoding="utf-8")
        tmp.replace(md_path)
        steps["md_saved"] = _step("done", path=str(md_path))
    except Exception as exc:
        steps["md_saved"] = _step("failed", error=str(exc))
        await _store(
            db, doc, sha256, pdf, len(data), markdown, md_path, steps,
            DocumentStatus.failed, f"markdown save failed: {exc}",
        )
        return "failed", steps

    status = DocumentStatus.needs_ocr if looks_scanned(markdown) else DocumentStatus.converted
    steps["db_stored"] = _step("done")
    await _store(db, doc, sha256, pdf, len(data), markdown, md_path, steps, status, None)
    return "stored", steps


async def _run_pass(db, converter, md_dir: Path) -> None:
    pdfs = sorted(config.UPLOAD_DIR.rglob("*.pdf")) if config.UPLOAD_DIR.exists() else []
    counts = {"stored": 0, "skipped": 0, "failed": 0}

    for i, pdf in enumerate(pdfs, 1):
        try:
            outcome, steps = await process_one(db, converter, pdf, md_dir)
        except Exception as exc:
            outcome = "failed"
            steps = {"discovered": _step("failed", error=str(exc))}
        counts[outcome] += 1
        detail = " ".join(f"{name}={info['status']}" for name, info in steps.items())
        print(f"[{i}/{len(pdfs)}] {pdf.name}: {detail} -> {outcome}")

    print(
        f"done: {counts['stored']} stored, "
        f"{counts['skipped']} skipped, {counts['failed']} failed"
    )


async def main(interval: int | None = None) -> None:
    await ensure_indexes()
    db = get_db()
    try:
        converter = MarkItDownConverter()
        md_dir = config.UPLOAD_DIR.parent / "markdown"
        while True:
            await _run_pass(db, converter, md_dir)
            if interval is None:
                break
            print(f"waiting {interval}s until next pass (Ctrl+C to stop)")
            await asyncio.sleep(interval)
    finally:
        await close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--interval",
        type=int,
        metavar="SECONDS",
        help="repeat every SECONDS instead of running once (scheduled mode)",
    )
    asyncio.run(main(interval=parser.parse_args().interval))
