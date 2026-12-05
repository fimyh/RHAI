from datetime import UTC, datetime
from pathlib import Path

from pytest import fixture, raises

from app import config
from app.models import CVProfile, DocumentStatus
from scripts import extract_candidates
from tests.fakes import FakeCollection, FakeDB

MARKDOWN = "# Jane Doe\n\njane@example.com\n\n## Skills\n\nPython, FastAPI\n"


class FakeExtractor:
    def __init__(self, profile=None, error=None) -> None:
        self.profile = profile or CVProfile(email="jane@example.com", skills=["Python"])
        self.error = error
        self.texts: list[str] = []
        self.model = "fake-model"
        self.prompt_version = "fake-v1"
        self.tokens_used = 42

    async def extract(self, markdown: str) -> CVProfile:
        self.texts.append(markdown)
        if self.error is not None:
            raise self.error
        return self.profile


class FailingCandidates(FakeCollection):
    async def insert_one(self, doc):
        raise RuntimeError("db down")


class FailingProfiles(FakeCollection):
    async def insert_one(self, doc):
        raise RuntimeError("db down")


@fixture
def env(tmp_path, monkeypatch):
    db = FakeDB()
    extractor = FakeExtractor()
    monkeypatch.setattr(config, "MD_BACKUP_DIR", tmp_path / "extracted_md")

    async def noop(*args, **kwargs):
        return None

    monkeypatch.setattr(extract_candidates, "get_db", lambda: db)
    monkeypatch.setattr(extract_candidates, "ensure_indexes", noop)
    monkeypatch.setattr(extract_candidates, "close", noop)
    monkeypatch.setattr(extract_candidates, "build_extractor", lambda: extractor)
    return db, extractor


async def _insert_doc(db, markdown=MARKDOWN, **extra):
    result = await db.documents.insert_one(
        {
            "status": DocumentStatus.converted.value,
            "storage_ref": "cv.pdf",
            "sha256": "test-sha",
            "markdown": markdown,
            "claimed_at": None,
            "created_at": datetime.now(UTC),
            **extra,
        }
    )
    return result.inserted_id


async def test_extracts_candidate_and_marks_done(env, capsys):
    db, extractor = env
    doc_id = await _insert_doc(db)

    await extract_candidates.main()

    candidate = db.candidates.docs[0]
    assert candidate["document_id"] == doc_id
    assert candidate["email"] == "jane@example.com"
    assert candidate["extraction_model"] == "fake-model"
    assert candidate["prompt_version"] == "fake-v1"
    profile = db.candidate_profiles.docs[0]
    assert profile["document_id"] == doc_id
    assert profile["contact"]["email"] == "jane@example.com"
    assert profile["metadata"]["extraction_model"] == "fake-model"
    assert profile["metadata"]["schema_version"] == "candidate-profile-v1"
    doc = db.documents.docs[0]
    assert doc["status"] == DocumentStatus.done
    assert doc["tokens_used"] == 42
    assert doc["markdown"] == MARKDOWN
    assert doc["steps"]["extract"]["status"] == "done"
    assert doc["steps"]["candidate_saved"]["status"] == "done"
    assert doc["steps"]["profile_saved"]["status"] == "done"
    assert (Path(config.MD_BACKUP_DIR) / "test-sha.md").read_text(encoding="utf-8") == MARKDOWN
    assert doc["steps"]["md_backup_saved"]["status"] == "done"
    assert extractor.texts == [MARKDOWN]
    assert "done: 1 done, 0 skipped, 0 failed" in capsys.readouterr().out


async def test_archived_document_is_not_reprocessed(env):
    db, extractor = env
    await _insert_doc(db, archived=True)

    await extract_candidates.main()

    assert db.candidates.docs == []
    assert extractor.texts == []


async def test_skips_document_with_existing_candidate(env):
    db, extractor = env
    doc_id = await _insert_doc(db)
    await db.candidates.insert_one({"document_id": doc_id})
    await db.candidate_profiles.insert_one({"document_id": doc_id})
    extractor.error = AssertionError("must not extract")

    await extract_candidates.main()

    assert extractor.texts == []
    assert db.documents.docs[0]["status"] == DocumentStatus.done
    assert db.documents.docs[0]["steps"]["extract"]["status"] == "skipped"


async def test_backfills_profile_when_legacy_candidate_exists(env):
    db, extractor = env
    doc_id = await _insert_doc(db)
    await db.candidates.insert_one({"document_id": doc_id, "email": "old@example.com"})

    await extract_candidates.main()

    assert extractor.texts == [MARKDOWN]
    assert db.candidates.docs[0]["email"] == "jane@example.com"
    assert db.candidate_profiles.docs[0]["contact"]["email"] == "jane@example.com"
    assert db.documents.docs[0]["steps"]["profile_saved"]["status"] == "done"


async def test_profile_backfill_failure_keeps_legacy_candidate_done(env):
    db, extractor = env
    doc_id = await _insert_doc(db)
    await db.candidates.insert_one({"document_id": doc_id, "email": "old@example.com"})
    extractor.error = RuntimeError("llm down")

    await extract_candidates.main()

    assert db.candidates.docs[0]["email"] == "old@example.com"
    assert db.candidate_profiles.docs == []
    doc = db.documents.docs[0]
    assert doc["status"] == DocumentStatus.done
    assert doc["steps"]["extract"]["status"] == "failed"


async def test_reuses_existing_markdown_backup(env, monkeypatch):
    db, _ = env
    backup = Path(config.MD_BACKUP_DIR) / "test-sha.md"
    backup.parent.mkdir(parents=True, exist_ok=True)
    backup.write_text(MARKDOWN, encoding="utf-8")
    await _insert_doc(db, md_backup_ref=str(backup))

    def boom(*args):
        raise AssertionError("backup must not be rewritten")

    monkeypatch.setattr(extract_candidates, "save_markdown_backup", boom)

    await extract_candidates.main()

    assert db.documents.docs[0]["steps"]["md_backup_saved"]["status"] == "done"
    assert db.documents.docs[0]["md_backup_ref"] == str(backup)


async def test_force_refreshes_every_done_document(env):
    db, extractor = env
    first = await _insert_doc(db, status=DocumentStatus.done.value, sha256="sha-1")
    second = await _insert_doc(db, status=DocumentStatus.done.value, sha256="sha-2")

    await extract_candidates.main(refresh=True)

    assert extractor.texts == [MARKDOWN, MARKDOWN]
    assert db.candidate_profiles.docs[0]["document_id"] == first
    assert db.candidate_profiles.docs[1]["document_id"] == second
    assert len(db.candidate_profiles.docs) == 2


async def test_force_refreshes_existing_candidate_in_place(env):
    db, extractor = env
    doc_id = await _insert_doc(db, status=DocumentStatus.done.value)
    await db.candidates.insert_one(
        {
            "document_id": doc_id,
            "email": "old@example.com",
            "created_at": datetime.now(UTC),
            "extraction_model": "old-model",
            "prompt_version": "v0",
        }
    )
    await db.candidate_profiles.insert_one(
        {
            "document_id": doc_id,
            "contact": {"email": "old@example.com"},
            "created_at": datetime.now(UTC),
        }
    )
    original = dict(db.candidates.docs[0])
    original_profile = dict(db.candidate_profiles.docs[0])

    await extract_candidates.main(refresh=True)

    assert len(db.candidates.docs) == 1
    updated = db.candidates.docs[0]
    assert updated["_id"] == original["_id"]
    assert updated["created_at"] == original["created_at"]
    assert updated["email"] == "jane@example.com"
    assert updated["extraction_model"] == "fake-model"
    assert updated["prompt_version"] == "fake-v1"
    assert len(db.candidate_profiles.docs) == 1
    updated_profile = db.candidate_profiles.docs[0]
    assert updated_profile["_id"] == original_profile["_id"]
    assert updated_profile["created_at"] == original_profile["created_at"]
    assert updated_profile["contact"]["email"] == "jane@example.com"
    assert db.documents.docs[0]["status"] == DocumentStatus.done
    assert db.documents.docs[0]["steps"]["candidate_saved"]["status"] == "updated"
    assert db.documents.docs[0]["steps"]["profile_saved"]["status"] == "updated"
    assert extractor.texts == [MARKDOWN]


async def test_force_keeps_stored_extraction_when_the_llm_falls_back(env):
    # A transient provider error must not replace a real extraction with an offline shell.
    db, extractor = env
    doc_id = await _insert_doc(db, status=DocumentStatus.done.value)
    await db.candidates.insert_one(
        {
            "document_id": doc_id,
            "email": "llm@example.com",
            "extraction_model": "deepseek/some-model",
            "skills": ["Python"],
        }
    )
    await db.candidate_profiles.insert_one(
        {"document_id": doc_id, "contact": {"email": "llm@example.com"}}
    )
    extractor.used_fallback = True

    await extract_candidates.main(refresh=True)

    assert db.candidates.docs[0]["email"] == "llm@example.com"
    assert db.candidates.docs[0]["extraction_model"] == "deepseek/some-model"
    assert db.documents.docs[0]["status"] == DocumentStatus.done
    assert db.documents.docs[0]["steps"]["extract"]["status"] == "skipped"


async def test_force_failure_keeps_existing_candidate_and_done_status(env):
    db, extractor = env
    doc_id = await _insert_doc(db, status=DocumentStatus.done.value)
    await db.candidates.insert_one({"document_id": doc_id, "email": "old@example.com"})
    extractor.error = ValueError("boom")

    await extract_candidates.main(refresh=True)

    assert db.candidates.docs[0]["email"] == "old@example.com"
    assert db.documents.docs[0]["status"] == DocumentStatus.done
    assert db.documents.docs[0]["steps"]["extract"]["status"] == "failed"


async def test_empty_markdown_marks_needs_ocr(env):
    db, extractor = env
    await _insert_doc(db, markdown="")

    await extract_candidates.main()

    assert db.documents.docs[0]["status"] == DocumentStatus.needs_ocr
    assert db.documents.docs[0]["steps"]["extract"]["status"] == "skipped"
    assert db.candidates.docs == []
    assert extractor.texts == []


async def test_extraction_failure_records_failed(env, capsys):
    db, extractor = env
    await _insert_doc(db)
    extractor.error = ValueError("boom")

    await extract_candidates.main()

    doc = db.documents.docs[0]
    assert doc["status"] == DocumentStatus.failed
    assert "ValueError" in doc["error"]
    assert doc["steps"]["extract"]["status"] == "failed"
    assert db.candidates.docs == []
    assert "done: 0 done, 0 skipped, 1 failed" in capsys.readouterr().out


async def test_candidate_save_failure_records_failed(env):
    db, extractor = env
    await _insert_doc(db)
    db.candidates = FailingCandidates()

    await extract_candidates.main()

    doc = db.documents.docs[0]
    assert doc["status"] == DocumentStatus.failed
    assert doc["steps"]["extract"]["status"] == "done"
    assert doc["steps"]["candidate_saved"]["status"] == "failed"


async def test_profile_save_failure_records_failed(env):
    db, _ = env
    await _insert_doc(db)
    db.candidate_profiles = FailingProfiles()

    await extract_candidates.main()

    doc = db.documents.docs[0]
    assert doc["status"] == DocumentStatus.failed
    assert doc["steps"]["candidate_saved"]["status"] == "done"
    assert doc["steps"]["profile_saved"]["status"] == "failed"
    assert "profile save failed" in doc["error"]


async def test_scheduled_mode_reruns_and_skips_completed(env, capsys, monkeypatch):
    db, extractor = env
    await _insert_doc(db)
    sleeps = []

    async def fake_sleep(seconds):
        sleeps.append(seconds)
        if len(sleeps) == 2:
            raise KeyboardInterrupt

    monkeypatch.setattr(extract_candidates.asyncio, "sleep", fake_sleep)

    with raises(KeyboardInterrupt):
        await extract_candidates.main(interval=7)

    out = capsys.readouterr().out
    assert "done: 1 done, 0 skipped, 0 failed" in out
    assert "done: 0 done, 0 skipped, 0 failed" in out
    assert sleeps == [7, 7]
    assert len(extractor.texts) == 1


async def test_second_candidate_with_the_same_email_is_flagged_as_duplicate(env):
    db, extractor = env
    first = await _insert_doc(db)
    second = await _insert_doc(db)

    await extract_candidates.main()

    by_document = {doc["document_id"]: doc for doc in db.candidates.docs}
    assert by_document[first]["duplicate_of"] is None
    assert by_document[second]["duplicate_of"] == str(first)
    assert by_document[first]["dedupe_key"] == by_document[second]["dedupe_key"]
