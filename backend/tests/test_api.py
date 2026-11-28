import hashlib
from pathlib import Path

from bson import ObjectId
from httpx import ASGITransport, AsyncClient
from pytest import fixture

from app import config
from app.converter import looks_scanned
from app.main import app
from app.routers import candidates, documents
from tests.fakes import FakeDB

PDF = b"%PDF-1.4\njohn.doe@example.com\nPython\n"


@fixture
def db(monkeypatch):
    fake = FakeDB()
    monkeypatch.setattr(documents, "get_db", lambda: fake)
    monkeypatch.setattr(candidates, "get_db", lambda: fake)
    return fake


@fixture
async def client(db, tmp_path, monkeypatch):
    # ASGITransport does not run the lifespan: these tests never touch MongoDB.
    monkeypatch.setattr(config, "UPLOAD_DIR", tmp_path)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        yield c


async def _upload(client, data=PDF, name="cv.pdf"):
    return await client.post("/documents", files={"file": (name, data, "application/pdf")})


async def test_health(client):
    response = await client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_looks_scanned():
    assert looks_scanned("")
    assert looks_scanned("Page 1")
    assert not looks_scanned("x" * 500)


async def test_rejects_non_pdf(client, db):
    response = await client.post(
        "/documents", files={"file": ("cv.txt", b"not a pdf", "text/plain")}
    )
    assert response.status_code == 415
    assert db.documents.docs == []


async def test_upload_queues_document_and_saves_pdf(client, db, tmp_path):
    response = await _upload(client)
    assert response.status_code == 202
    body = response.json()
    assert body["status"] == "queued"
    assert body["original_filename"] == "cv.pdf"

    doc = db.documents.docs[0]
    assert body["id"] == str(doc["_id"])
    assert doc["sha256"] == hashlib.sha256(PDF).hexdigest()
    assert doc["size_bytes"] == len(PDF)
    assert doc["attempts"] == 0
    assert doc["markdown"] is None
    assert Path(doc["storage_ref"]).read_bytes() == PDF
    assert Path(doc["storage_ref"]).parent == tmp_path


async def test_upload_dedupes_by_sha256(client, db, tmp_path):
    first = (await _upload(client)).json()
    second = (await _upload(client)).json()

    assert first["id"] == second["id"]
    assert len(db.documents.docs) == 1
    assert len(list(tmp_path.iterdir())) == 1


async def test_upload_rejects_file_over_cap(client, db, monkeypatch):
    monkeypatch.setattr(config, "MAX_UPLOAD_BYTES", 8)
    response = await _upload(client, data=b"%PDF-1234")
    assert response.status_code == 413
    assert db.documents.docs == []


async def test_get_document_by_id(client):
    created = (await _upload(client)).json()
    response = await client.get(f"/documents/{created['id']}")
    assert response.status_code == 200
    assert response.json() == created


async def test_get_document_rejects_invalid_and_unknown_ids(client):
    assert (await client.get("/documents/not-an-id")).status_code == 404
    assert (await client.get("/documents/000000000000000000000000")).status_code == 404


async def test_list_candidates_returns_paginated_items(client, db):
    await db.candidates.insert_one(
        {
            "document_id": "000000000000000000000001",
            "full_name": "Jane Doe",
            "email": "jane@example.com",
            "location": "Paris",
            "skills": ["Python", "FastAPI"],
            "experiences": [{"title": "Backend Developer", "company": "Acme"}],
            "phone": "secret",
            "summary": "sensitive",
        }
    )

    response = await client.get("/candidates?page=1&page_size=5")
    assert response.status_code == 200
    body = response.json()
    assert body["total"] == 1
    assert body["page"] == 1
    assert body["page_size"] == 5
    assert body["items"][0]["full_name"] == "Jane Doe"
    assert body["items"][0]["skills"] == ["Python", "FastAPI"]
    assert "phone" not in body["items"][0]
    assert "summary" not in body["items"][0]


async def test_list_candidates_filters_query(client, db):
    await db.candidates.insert_one({"document_id": "1", "full_name": "Jane Doe", "email": "jane@x.com", "skills": ["Python"], "experiences": []})
    await db.candidates.insert_one({"document_id": "2", "full_name": "Bob Roe", "email": "bob@x.com", "skills": ["Go"], "experiences": []})

    response = await client.get("/candidates?q=python&page=1&page_size=5")
    assert response.status_code == 200
    body = response.json()
    assert body["total"] == 1
    assert body["items"][0]["full_name"] == "Jane Doe"


async def test_get_candidate_profile_returns_normalized_view(client, db):
    document_id = ObjectId()
    await db.candidate_profiles.insert_one(
        {
            "document_id": document_id,
            "full_name": "Jane Doe",
            "contact": {
                "email": "jane@example.com",
                "phone": "secret",
                "location": {"city": "Fès", "country": "Morocco"},
            },
            "work_experience": [
                {
                    "job_title": "Backend Developer",
                    "company": "Acme",
                    "is_current": True,
                    "responsibilities": ["Built APIs"],
                }
            ],
            "skills": ["Python"],
            "summary": "sensitive",
            "metadata": {
                "source_language": "fr",
                "extracted_language": "fr",
                "schema_version": "candidate-profile-v1",
                "extraction_model": "local-markdown-v4",
                "prompt_version": "v4",
            },
        }
    )

    response = await client.get(f"/candidates/{document_id}/profile")
    assert response.status_code == 200
    body = response.json()
    assert body["contact"]["location"]["country"] == "Morocco"
    assert body["work_experience"][0]["is_current"] is True
    assert body["metadata"]["extracted_language"] == "fr"
    assert "phone" not in body["contact"]

    assert (await client.get("/candidates/not-an-id/profile")).status_code == 404
    assert (await client.get("/candidates/000000000000000000000000/profile")).status_code == 404
