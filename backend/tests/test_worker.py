from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from bson import ObjectId

from app import config, worker
from app.models import DocumentStatus
from tests.fakes import FakeDB


@pytest.fixture(autouse=True)
def _backup_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "MD_BACKUP_DIR", tmp_path / "extracted_md")


async def test_requeue_stale_only_touches_old_claims():
    db = FakeDB()
    old = await db.documents.insert_one(
        {
            "status": DocumentStatus.converting.value,
            "claimed_at": datetime.now(UTC) - worker.STALE_AFTER - timedelta(minutes=1),
        }
    )
    fresh = await db.documents.insert_one(
        {
            "status": DocumentStatus.converting.value,
            "claimed_at": datetime.now(UTC),
        }
    )

    assert await worker.requeue_stale(db) == 1
    assert (await db.documents.find_one({"_id": old.inserted_id}))["status"] == DocumentStatus.queued
    assert (await db.documents.find_one({"_id": fresh.inserted_id}))["status"] == DocumentStatus.converting


async def test_claim_one_takes_oldest_queued_and_increments_attempts():
    db = FakeDB()
    now = datetime.now(UTC)
    older = await db.documents.insert_one(
        {"status": DocumentStatus.queued.value, "created_at": now - timedelta(hours=1), "attempts": 0}
    )
    newer = await db.documents.insert_one(
        {"status": DocumentStatus.queued.value, "created_at": now, "attempts": 0}
    )

    claimed = await worker.claim_one(db)
    assert claimed["_id"] == older.inserted_id
    assert claimed["status"] == DocumentStatus.converting
    assert claimed["attempts"] == 1
    assert claimed["claimed_at"] is not None

    assert (await worker.claim_one(db))["_id"] == newer.inserted_id
    assert await worker.claim_one(db) is None


MARKDOWN = """# Jane Doe

jane@example.com
Location: Paris

## Summary

Backend developer with five years of experience building APIs and data pipelines.

## Skills

Python, FastAPI, MongoDB, Docker, Git, pytest, Linux, REST
"""


async def _insert_doc(db):
    doc_id = ObjectId()
    await db.documents.insert_one({"_id": doc_id, "storage_ref": "cv.pdf", "sha256": "test-sha"})
    return doc_id


async def test_process_finishes_job_after_conversion(monkeypatch):
    db = FakeDB()
    doc_id = await _insert_doc(db)
    monkeypatch.setattr(worker.converter, "to_markdown", lambda _: MARKDOWN)

    await worker.process(db, {"_id": doc_id, "storage_ref": "cv.pdf", "sha256": "test-sha"})

    stored = await db.documents.find_one({"_id": doc_id})
    assert stored["status"] == DocumentStatus.done
    assert stored["markdown"] == MARKDOWN
    assert stored["converter"] == "markitdown"
    assert stored["steps"]["extract"]["status"] == "done"
    assert stored["steps"]["candidate_saved"]["status"] == "done"
    backup = Path(config.MD_BACKUP_DIR) / "test-sha.md"
    assert backup.read_text(encoding="utf-8") == MARKDOWN
    assert stored["md_backup_ref"] == str(backup)
    assert stored["steps"]["md_backup_saved"]["status"] == "done"
    candidate = db.candidates.docs[0]
    assert candidate["document_id"] == doc_id
    assert candidate["email"] == "jane@example.com"
    profile = db.candidate_profiles.docs[0]
    assert profile["document_id"] == doc_id
    assert profile["contact"]["email"] == "jane@example.com"
    assert profile["metadata"]["schema_version"] == "candidate-profile-v1"


async def test_process_marks_scanned_pdf_as_needs_ocr(monkeypatch):
    db = FakeDB()
    doc_id = await _insert_doc(db)
    monkeypatch.setattr(worker.converter, "to_markdown", lambda _: "Page 1")

    await worker.process(db, {"_id": doc_id, "storage_ref": "cv.pdf", "sha256": "test-sha"})

    stored = await db.documents.find_one({"_id": doc_id})
    assert stored["status"] == DocumentStatus.needs_ocr
    assert stored["markdown"] == "Page 1"
    assert db.candidates.docs == []


async def test_process_records_extraction_failure(monkeypatch):
    db = FakeDB()
    doc_id = await _insert_doc(db)
    monkeypatch.setattr(worker.converter, "to_markdown", lambda _: MARKDOWN)

    async def boom(_):
        raise ValueError("bad extraction")

    monkeypatch.setattr(worker.extractor, "extract", boom)

    await worker.process(db, {"_id": doc_id, "storage_ref": "cv.pdf", "sha256": "test-sha"})

    stored = await db.documents.find_one({"_id": doc_id})
    assert stored["status"] == DocumentStatus.failed
    assert "ValueError" in stored["error"]
    assert stored["steps"]["extract"]["status"] == "failed"
    assert db.candidates.docs == []


async def test_process_records_conversion_failure(monkeypatch):
    db = FakeDB()
    doc_id = await _insert_doc(db)

    def boom(_):
        raise ValueError("encrypted")

    monkeypatch.setattr(worker.converter, "to_markdown", boom)

    await worker.process(db, {"_id": doc_id, "storage_ref": "cv.pdf", "sha256": "test-sha"})

    stored = await db.documents.find_one({"_id": doc_id})
    assert stored["status"] == DocumentStatus.failed
    assert "encrypted" in stored["error"]
    assert stored.get("markdown") is None


class _StopRun(Exception):
    pass


async def test_run_sweeps_stale_claims_on_interval(monkeypatch):
    db = FakeDB()
    sweeps = []
    sleeps = []

    async def noop(*args, **kwargs):
        return None

    async def fake_requeue(db_arg):
        sweeps.append(db_arg)
        if len(sweeps) == 3:
            raise _StopRun
        return 0

    async def fake_sleep(seconds):
        sleeps.append(seconds)

    monkeypatch.setattr(worker, "get_db", lambda: db)
    monkeypatch.setattr(worker, "ensure_indexes", noop)
    monkeypatch.setattr(worker, "claim_one", noop)
    monkeypatch.setattr(worker, "requeue_stale", fake_requeue)
    monkeypatch.setattr(worker, "SWEEP_INTERVAL_SECONDS", 0)
    monkeypatch.setattr(worker.asyncio, "sleep", fake_sleep)

    with pytest.raises(_StopRun):
        await worker.run()

    assert sweeps == [db, db, db]
    assert sleeps == [worker.IDLE_SLEEP_SECONDS] * 2
