import hashlib
from datetime import UTC, datetime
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
    monkeypatch.setattr(config, "MD_BACKUP_DIR", tmp_path / "extracted_md")
    monkeypatch.setattr(config, "ARCHIVE_DIR", tmp_path / "archive")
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
    first = await _upload(client)
    second = await _upload(client)

    assert first.status_code == 202
    assert second.status_code == 200  # already ingested: the UI warns on this
    assert first.json()["id"] == second.json()["id"]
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


async def test_list_documents_newest_first_and_excludes_archived(client, db):
    for name, at, archived in [
        ("old.pdf", datetime(2026, 1, 1, tzinfo=UTC), False),
        ("new.pdf", datetime(2026, 2, 1, tzinfo=UTC), False),
        ("gone.pdf", datetime(2026, 3, 1, tzinfo=UTC), True),
    ]:
        await db.documents.insert_one(
            {
                "status": "done",
                "original_filename": name,
                "created_at": at,
                "archived": archived,
            }
        )

    body = (await client.get("/documents")).json()
    assert [doc["original_filename"] for doc in body] == ["new.pdf", "old.pdf"]


async def test_get_document_exposes_tokens_used(client, db):
    created = (await _upload(client)).json()
    assert created["tokens_used"] == 0
    doc = db.documents.docs[0]
    await db.documents.update_one({"_id": doc["_id"]}, {"$set": {"tokens_used": 17}})
    assert (await client.get(f"/documents/{created['id']}")).json()["tokens_used"] == 17


async def test_download_document_pdf(client):
    created = (await _upload(client)).json()
    response = await client.get(f"/documents/{created['id']}/download")
    assert response.status_code == 200
    assert response.content == PDF
    assert "attachment" in response.headers["content-disposition"]
    assert "cv.pdf" in response.headers["content-disposition"]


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
            "quality": {"score": 7, "verdict": "Roles lack dates", "gaps": ["no summary"], "flags": []},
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
    # The list carries the score alone; the verdict text belongs to the profile endpoint.
    assert body["items"][0]["quality_score"] == 7
    assert "quality" not in body["items"][0]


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


async def test_list_candidates_filters_favorites(client, db):
    await db.candidates.insert_one({"document_id": "1", "full_name": "Jane", "favorite": True, "experiences": []})
    await db.candidates.insert_one({"document_id": "2", "full_name": "Bob", "favorite": False, "experiences": []})
    await db.candidates.insert_one({"document_id": "3", "full_name": "Unknown", "experiences": []})

    body = (await client.get("/candidates?favorite=true")).json()
    assert body["total"] == 1
    assert body["items"][0]["full_name"] == "Jane"
    assert (await client.get("/candidates?favorite=false")).json()["total"] == 1


async def test_list_candidates_combines_filters(client, db):
    await db.candidates.insert_many(
        [
            {
                "document_id": "1",
                "full_name": "Ada Doe",
                "email": "ada@example.com",
                "phone": "+212600000000",
                "city": "Casablanca",
                "skills": ["Python", "JIRA"],
                "experiences": [{"title": "QA Engineer", "company": "Acme"}],
                "education": [{"degree": "Master", "institution": "ENSA"}],
                "languages": [{"language": "English", "level": "fluent"}],
                "rh_rating": 8,
                "favorite": True,
                "quality": {"score": 8, "verdict": "Roles lack dates"},
                "created_at": datetime(2026, 3, 1, tzinfo=UTC),
            },
            {
                "document_id": "2",
                "full_name": "Bob Roe",
                "email": "bob@example.com",
                "city": "Paris",
                "skills": ["Python"],
                "experiences": [{"title": "Developer", "company": "Other"}],
                "education": [{"degree": "Licence", "institution": "Sorbonne"}],
                "languages": [{"language": "French"}],
                "rh_rating": 3,
                "source_language": "fr",
                "created_at": datetime(2026, 1, 1, tzinfo=UTC),
            },
        ]
    )

    async def count(**params) -> int:
        return (await client.get("/candidates", params=params)).json()["total"]

    # Every criterion ANDs, and repeated skills mean "must have all of them".
    assert await count(skills=["Python", "JIRA"]) == 1
    assert await count(skills=["Python", "COBOL"]) == 0
    assert await count(city="casa") == 1
    assert await count(role="engineer", language="english") == 1
    assert await count(company="other", min_rating=5) == 0
    assert await count(max_rating=5) == 1
    assert await count(degree="licence") == 1
    assert await count(school="ensA") == 1
    assert await count(phone="6000") == 1
    assert await count(imported_from="2026-02-01") == 1
    assert await count(imported_to="2026-02-01") == 1
    assert await count(name="ada", favorite=True) == 1
    assert await count(min_quality=7) == 1
    assert await count(min_quality=9) == 0
    assert await count(source_language="FR") == 1
    assert await count(notes="no notes at all") == 0


async def test_list_candidates_filters_archived(client, db):
    await db.candidates.insert_one({"document_id": "1", "full_name": "Active", "experiences": []})
    await db.candidates.insert_one(
        {"document_id": "2", "full_name": "Archived", "archived": True, "experiences": []}
    )

    assert (await client.get("/candidates")).json()["total"] == 1
    body = (await client.get("/candidates?archived=true")).json()
    assert body["total"] == 1
    assert body["items"][0]["full_name"] == "Archived"
    assert (await client.get("/candidates?archived=false")).json()["total"] == 1


async def test_favorite_persists_and_is_listed(client, db):
    oid = ObjectId()
    await db.candidates.insert_one({"document_id": oid, "full_name": "Jane Doe", "experiences": []})

    response = await client.patch(f"/candidates/{oid}/favorite", json={"favorite": True})

    assert response.status_code == 200
    assert response.json() == {"document_id": str(oid), "favorite": True}
    assert db.candidates.docs[0]["favorite"] is True
    body = (await client.get("/candidates")).json()
    assert body["items"][0]["favorite"] is True


async def test_rh_feedback_persists_on_candidate_and_is_served(client, db):
    oid = ObjectId()
    await db.candidates.insert_one({"document_id": oid, "full_name": "Jane Doe", "experiences": []})
    await db.candidate_profiles.insert_one({"document_id": oid, "full_name": "Jane Doe"})

    response = await client.patch(
        f"/candidates/{oid}/feedback",
        json={"felt_experience": "Good team fit", "rh_judgment": "Hire", "rh_rating": 8},
    )

    assert response.status_code == 200
    assert db.candidates.docs[0]["felt_experience"] == "Good team fit"
    assert db.candidates.docs[0]["rh_rating"] == 8
    assert "felt_experience" not in db.candidate_profiles.docs[0]
    body = (await client.get(f"/candidates/{oid}/profile")).json()
    assert body["felt_experience"] == "Good team fit"
    assert body["rh_judgment"] == "Hire"
    assert body["rh_rating"] == 8

    assert (await client.patch(f"/candidates/{oid}/feedback", json={"rh_rating": 11})).status_code == 422
    assert (await client.patch(f"/candidates/{oid}/feedback", json={"rh_judgment": "x" * 17})).status_code == 422
    other = ObjectId()
    assert (await client.patch(f"/candidates/{other}/feedback", json={"rh_rating": 5})).status_code == 404


async def test_update_profile_edits_both_collections(client, db):
    oid = ObjectId()
    await db.candidates.insert_one(
        {
            "document_id": oid,
            "full_name": "Jane Doe",
            "email": "old@example.com",
            "phone": "secret",
            "date_of_birth": "1990-01-02",
            "skills": ["Old"],
            "experiences": [],
            "extraction_model": "fake-model",
            "prompt_version": "fake-v1",
            "quality": {"score": 6, "verdict": "Roles lack dates", "gaps": ["no summary"], "flags": []},
        }
    )
    await db.candidate_profiles.insert_one(
        {
            "document_id": oid,
            "full_name": "Jane Doe",
            "contact": {"email": "old@example.com", "phone": "secret"},
            "work_experience": [],
            "skills": ["Old"],
            "metadata": {"extraction_model": "fake-model", "prompt_version": "fake-v1"},
        }
    )

    response = await client.put(
        f"/candidates/{oid}/profile",
        json={
            "full_name": "Jane Roe",
            "contact": {"email": "new@example.com", "location": {"city": "Paris", "country": "France"}},
            "work_experience": [
                {
                    "job_title": "Engineer",
                    "company": "Acme",
                    "start_date": "2020-01-01T00:00:00Z",
                    "is_current": True,
                    "responsibilities": ["Built APIs"],
                }
            ],
            "skills": ["Python"],
            "summary": "New summary",
            # The UI posts the whole GET shape back, quality included; it must not overwrite the AI read.
            "quality": {"score": 1, "verdict": "should be ignored"},
        },
    )

    assert response.status_code == 200
    body = response.json()
    assert body["full_name"] == "Jane Roe"
    assert body["contact"] == {
        "email": "new@example.com",
        "location": {"city": "Paris", "country": "France"},
    }
    assert body["work_experience"][0]["job_title"] == "Engineer"
    candidate = db.candidates.docs[0]
    assert candidate["email"] == "new@example.com"
    assert candidate["skills"] == ["Python"]
    assert candidate["experiences"][0]["title"] == "Engineer"
    assert candidate["phone"] == "secret"
    assert candidate["extraction_model"] == "fake-model"
    # The AI read is not part of the editable profile, so an RH edit must leave it intact.
    assert candidate["quality"]["score"] == 6
    assert body["quality"]["verdict"] == "Roles lack dates"
    profile = db.candidate_profiles.docs[0]
    assert profile["contact"]["phone"] == "secret"
    assert profile["metadata"]["extraction_model"] == "fake-model"


async def test_archive_candidate_moves_files_and_hides_records(client, db, tmp_path):
    created = (await _upload(client)).json()
    doc_id = created["id"]
    oid = ObjectId(doc_id)
    sha = db.documents.docs[0]["sha256"]
    md_dir = Path(config.MD_BACKUP_DIR)
    md_dir.mkdir(parents=True, exist_ok=True)
    md = md_dir / f"{sha}.md"
    md.write_text("cv text", encoding="utf-8")
    await db.documents.update_one({"_id": oid}, {"$set": {"md_backup_ref": str(md)}})
    await db.candidates.insert_one({"document_id": oid, "full_name": "Jane Doe", "experiences": []})
    await db.candidate_profiles.insert_one({"document_id": oid, "full_name": "Jane Doe"})

    response = await client.delete(f"/candidates/{doc_id}")

    assert response.status_code == 200
    assert response.json() == {"document_id": doc_id, "archived": True}
    assert (Path(config.ARCHIVE_DIR) / f"{sha}.pdf").read_bytes() == PDF
    assert (Path(config.ARCHIVE_DIR) / f"{sha}.md").read_text(encoding="utf-8") == "cv text"
    assert not md.exists()
    assert db.candidates.docs[0]["archived"] is True
    assert db.candidate_profiles.docs[0]["archived"] is True
    assert db.documents.docs[0]["archived"] is True
    assert (await client.get("/candidates")).json()["total"] == 0
    assert (await client.get(f"/candidates/{doc_id}/profile")).status_code == 404
