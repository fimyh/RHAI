import hashlib
from pathlib import Path

from pytest import fixture, raises

from app import config
from app.models import DocumentStatus
from scripts import process_pdfs
from tests.fakes import FakeDB

PDF = b"%PDF-1.4\njohn.doe@example.com\n"


class FakeConverter:
    def __init__(self, markdown: str = "x" * 300, error: Exception | None = None) -> None:
        self.markdown = markdown
        self.error = error
        self.calls: list[Path] = []

    def to_markdown(self, path: Path) -> str:
        self.calls.append(Path(path))
        if self.error is not None:
            raise self.error
        return self.markdown


@fixture
def env(tmp_path, monkeypatch):
    uploads = tmp_path / "uploads"
    uploads.mkdir()
    monkeypatch.setattr(config, "UPLOAD_DIR", uploads)

    db = FakeDB()
    converter = FakeConverter()

    async def noop(*args, **kwargs):
        return None

    monkeypatch.setattr(process_pdfs, "get_db", lambda: db)
    monkeypatch.setattr(process_pdfs, "ensure_indexes", noop)
    monkeypatch.setattr(process_pdfs, "close", noop)
    monkeypatch.setattr(process_pdfs, "MarkItDownConverter", lambda: converter)
    monkeypatch.setattr(process_pdfs, "build_ocr", lambda: None)
    return db, converter, uploads


def _write_pdf(uploads: Path, name: str = "cv.pdf", data: bytes = PDF) -> Path:
    path = uploads / name
    path.write_bytes(data)
    return path


async def test_process_all_converts_saves_md_and_stores_status(env, capsys):
    db, converter, uploads = env
    _write_pdf(uploads)

    await process_pdfs.main()

    sha = hashlib.sha256(PDF).hexdigest()
    md_path = uploads.parent / "markdown" / f"{sha}.md"
    doc = db.documents.docs[0]
    assert doc["status"] == DocumentStatus.converted
    assert doc["markdown"] == converter.markdown
    assert doc["md_storage_ref"] == str(md_path)
    assert md_path.read_text(encoding="utf-8") == converter.markdown
    assert all(
        doc["steps"][name]["status"] == "done" and "at" in doc["steps"][name]
        for name in ("discovered", "convert", "md_saved", "db_stored")
    )
    out = capsys.readouterr().out
    assert "discovered=done convert=done md_saved=done db_stored=done" in out
    assert "1 stored, 0 skipped, 0 failed" in out


async def test_process_all_skips_completed_document(env, capsys):
    db, converter, uploads = env
    pdf = _write_pdf(uploads)
    sha = hashlib.sha256(PDF).hexdigest()
    md_path = uploads.parent / "markdown" / f"{sha}.md"
    md_path.parent.mkdir(parents=True, exist_ok=True)
    md_path.write_text("saved", encoding="utf-8")
    await db.documents.insert_one(
        {
            "sha256": sha,
            "storage_ref": str(pdf),
            "markdown": "saved",
            "steps": {"db_stored": {"status": "done"}},
        }
    )
    converter.error = AssertionError("must not re-convert")

    await process_pdfs.main()

    assert converter.calls == []
    assert md_path.read_text(encoding="utf-8") == "saved"
    assert len(db.documents.docs) == 1
    assert "0 stored, 1 skipped, 0 failed" in capsys.readouterr().out


async def test_process_all_regenerates_missing_md_without_reconverting(env):
    db, converter, uploads = env
    pdf = _write_pdf(uploads)
    sha = hashlib.sha256(PDF).hexdigest()
    await db.documents.insert_one(
        {
            "sha256": sha,
            "storage_ref": str(pdf),
            "markdown": "stored",
            "steps": {"db_stored": {"status": "done"}},
        }
    )
    converter.error = AssertionError("must not re-convert")

    await process_pdfs.main()

    assert converter.calls == []
    md_path = uploads.parent / "markdown" / f"{sha}.md"
    assert md_path.read_text(encoding="utf-8") == "stored"
    doc = db.documents.docs[0]
    assert doc["steps"]["convert"]["status"] == "skipped"
    assert doc["steps"]["md_saved"]["status"] == "done"


async def test_process_all_keeps_a_done_document_done(env):
    db, converter, uploads = env
    pdf = _write_pdf(uploads)
    sha = hashlib.sha256(PDF).hexdigest()
    await db.documents.insert_one(
        {
            "sha256": sha,
            "storage_ref": str(pdf),
            "markdown": "y" * 300,
            "status": DocumentStatus.done.value,
            "steps": {},
        }
    )
    converter.error = AssertionError("must not re-convert")

    await process_pdfs.main()

    assert converter.calls == []
    assert db.documents.docs[0]["status"] == DocumentStatus.done
    assert (uploads.parent / "markdown" / f"{sha}.md").exists()


async def test_process_all_records_failure_and_continues(env, capsys):
    db, converter, uploads = env
    first = _write_pdf(uploads, "bad.pdf")
    _write_pdf(uploads, "good.pdf", b"%PDF-1.4\nsecond\n")

    def fail_first(path):
        converter.calls.append(Path(path))
        if Path(path) == first:
            raise ValueError("encrypted")
        return converter.markdown

    converter.to_markdown = fail_first

    await process_pdfs.main()

    docs = {doc["original_filename"]: doc for doc in db.documents.docs}
    assert docs["bad.pdf"]["status"] == DocumentStatus.failed
    assert docs["bad.pdf"]["steps"]["convert"]["status"] == "failed"
    assert "encrypted" in docs["bad.pdf"]["error"]
    assert docs["good.pdf"]["status"] == DocumentStatus.converted
    assert "1 stored, 0 skipped, 1 failed" in capsys.readouterr().out


async def test_process_all_marks_short_text_as_needs_ocr(env):
    db, converter, uploads = env
    _write_pdf(uploads)
    converter.markdown = "Page 1"

    await process_pdfs.main()

    assert db.documents.docs[0]["status"] == DocumentStatus.needs_ocr


async def test_process_all_recovers_short_text_with_ocr(env, monkeypatch):
    db, converter, uploads = env
    _write_pdf(uploads)
    converter.markdown = "Page 1"
    monkeypatch.setattr(process_pdfs, "build_ocr", lambda: FakeConverter(markdown="y" * 300))

    await process_pdfs.main()

    doc = db.documents.docs[0]
    assert doc["markdown"] == "y" * 300
    assert doc["converter"] == "rapidocr"
    assert doc["steps"]["ocr"]["status"] == "done"
    assert doc["status"] == DocumentStatus.converted


async def test_process_all_re_ocrs_a_stored_short_document(env, monkeypatch):
    db, converter, uploads = env
    pdf = _write_pdf(uploads)
    sha = hashlib.sha256(PDF).hexdigest()
    md_path = uploads.parent / "markdown" / f"{sha}.md"
    md_path.parent.mkdir(parents=True, exist_ok=True)
    md_path.write_text("Page 1", encoding="utf-8")
    await db.documents.insert_one(
        {
            "sha256": sha,
            "storage_ref": str(pdf),
            "markdown": "Page 1",
            "converter": "markitdown",
            "steps": {"db_stored": {"status": "done"}},
        }
    )
    converter.error = AssertionError("must not re-convert")
    monkeypatch.setattr(process_pdfs, "build_ocr", lambda: FakeConverter(markdown="z" * 300))

    await process_pdfs.main()

    assert converter.calls == []
    doc = db.documents.docs[0]
    assert doc["markdown"] == "z" * 300
    assert doc["status"] == DocumentStatus.converted
    assert md_path.read_text(encoding="utf-8") == "z" * 300


async def test_scheduled_mode_reruns_on_interval(env, capsys, monkeypatch):
    db, converter, uploads = env
    _write_pdf(uploads)
    sleeps = []

    async def fake_sleep(seconds):
        sleeps.append(seconds)
        if len(sleeps) == 2:
            raise KeyboardInterrupt

    monkeypatch.setattr(process_pdfs.asyncio, "sleep", fake_sleep)

    with raises(KeyboardInterrupt):
        await process_pdfs.main(interval=7)

    out = capsys.readouterr().out
    assert out.count("1 stored, 0 skipped, 0 failed") == 1
    assert out.count("0 stored, 1 skipped, 0 failed") == 1
    assert sleeps == [7, 7]
    assert len(converter.calls) == 1
