import hashlib
from datetime import UTC, datetime
from pathlib import Path

from bson import ObjectId
from httpx import ASGITransport, AsyncClient
from pytest import fixture

from app import config
from app import main as main_module
from app.auth import hash_password
from app.converter import looks_scanned
from app.main import app
from app.routers import auth as auth_router
from app.routers import (
    audit as audit_router,
    auth as auth_router,
    candidates,
    documents,
    roles as roles_router,
    users as users_router,
    workflow,
)
from tests.fakes import FakeDB

PDF = b"%PDF-1.4\njohn.doe@example.com\nPython\n"


@fixture
def db(monkeypatch):
    fake = FakeDB()
    monkeypatch.setattr(documents, "get_db", lambda: fake)
    monkeypatch.setattr(candidates, "get_db", lambda: fake)
    monkeypatch.setattr(workflow, "get_db", lambda: fake)
    monkeypatch.setattr(users_router, "get_db", lambda: fake)
    monkeypatch.setattr(roles_router, "get_db", lambda: fake)
    monkeypatch.setattr(auth_router, "get_db", lambda: fake)
    monkeypatch.setattr(audit_router, "get_db", lambda: fake)
    # The auth middleware now reads `users.token_version` on every request.
    monkeypatch.setattr(main_module, "get_db", lambda: fake)
    return fake


@fixture
def api_env(db, tmp_path, monkeypatch):
    monkeypatch.setattr(config, "UPLOAD_DIR", tmp_path)
    monkeypatch.setattr(config, "MD_BACKUP_DIR", tmp_path / "extracted_md")
    monkeypatch.setattr(config, "ARCHIVE_DIR", tmp_path / "archive")


@fixture
async def seeded_db(db):
    await db.users.insert_one(
        {"username": "tester", "password_hash": hash_password("secret"), "role": "recruiter"}
    )
    await db.users.insert_one(
        {"username": "guest", "password_hash": hash_password("secret"), "role": "guest"}
    )
    await db.users.insert_one(
        {"username": "boss", "password_hash": hash_password("secret"), "role": "admin"}
    )
    return db


@fixture
async def client(api_env, seeded_db):
    # ASGITransport does not run the lifespan: these tests never touch MongoDB.
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        login = await c.post(
            "/auth/login", json={"username": "tester", "password": "secret"}
        )
        assert login.status_code == 200
        yield c


@fixture
async def guest_client(api_env, seeded_db):
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        login = await c.post(
            "/auth/login", json={"username": "guest", "password": "secret"}
        )
        assert login.status_code == 200
        yield c


@fixture
async def admin_client(api_env, seeded_db):
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        login = await c.post("/auth/login", json={"username": "boss", "password": "secret"})
        assert login.status_code == 200
        yield c


@fixture
async def anonymous_client(api_env, seeded_db):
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


async def test_upload_needs_upload_permission(guest_client):
    assert (await _upload(guest_client)).status_code == 403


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


async def test_get_document_exposes_converter_and_steps(client, db):
    from datetime import datetime

    created = (await _upload(client)).json()
    doc = db.documents.docs[0]
    await db.documents.update_one(
        {"_id": doc["_id"]},
        {
            "$set": {
                "converter": "rapidocr",
                # Naive on purpose: Mongo returns naive UTC and the API must re-stamp it.
                "steps": {"ocr": {"status": "done", "at": datetime(2026, 12, 8, 23, 25, 8), "chars": 1230}},
            }
        },
    )

    body = (await client.get(f"/documents/{created['id']}")).json()

    assert body["converter"] == "rapidocr"
    assert body["steps"]["ocr"]["status"] == "done"
    assert body["steps"]["ocr"]["chars"] == 1230
    assert body["steps"]["ocr"]["at"].endswith("Z")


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


async def test_list_candidates_reports_the_text_source(client, db):
    plain = ObjectId()
    scanned = ObjectId()
    missing = ObjectId()
    for document_id in (plain, scanned, missing):
        await db.candidates.insert_one(
            {"document_id": document_id, "full_name": "Jane", "experiences": []}
        )
    await db.documents.insert_one({"_id": plain, "converter": "markitdown"})
    await db.documents.insert_one({"_id": scanned, "converter": "rapidocr"})

    body = (await client.get("/candidates?page_size=5")).json()

    by_id = {item["document_id"]: item["converter"] for item in body["items"]}
    assert by_id[str(plain)] == "markitdown"
    assert by_id[str(scanned)] == "rapidocr"
    assert by_id[str(missing)] is None


async def test_list_candidates_filters_query(client, db):
    await db.candidates.insert_one({"document_id": "1", "full_name": "Jane Doe", "email": "jane@x.com", "skills": ["Python"], "experiences": []})
    await db.candidates.insert_one({"document_id": "2", "full_name": "Bob Roe", "email": "bob@x.com", "skills": ["Go"], "experiences": []})

    response = await client.get("/candidates?q=python&page=1&page_size=5")
    assert response.status_code == 200
    body = response.json()
    assert body["total"] == 1
    assert body["items"][0]["full_name"] == "Jane Doe"


async def test_list_candidates_matches_ignoring_accents(client, db):
    await db.candidates.insert_one(
        {
            "document_id": "1",
            "full_name": "Hassane",
            "city": "Fes",
            "experiences": [{"title": "Ingénieur test et validation"}],
        }
    )

    response = await client.get(
        "/candidates", params={"city": "Fès", "role": "ingenieur test"}
    )
    assert response.status_code == 200
    assert response.json()["total"] == 1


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
                "country": "Morocco",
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
    # Countries are stored in English, so either spelling has to find the same candidate.
    assert await count(country="Morocco") == 1
    assert await count(country="maroc") == 1
    assert await count(country="spain") == 0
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


async def test_list_candidates_filters_archived(admin_client, client, guest_client, db):
    await db.candidates.insert_one({"document_id": "1", "full_name": "Active", "experiences": []})
    await db.candidates.insert_one(
        {"document_id": "2", "full_name": "Archived", "archived": True, "experiences": []}
    )

    assert (await admin_client.get("/candidates")).json()["total"] == 1
    body = (await admin_client.get("/candidates?archived=true")).json()
    assert body["total"] == 1
    assert body["items"][0]["full_name"] == "Archived"
    assert (await admin_client.get("/candidates?archived=false")).json()["total"] == 1
    # Soft-deleted records are admin-only.
    assert (await client.get("/candidates?archived=true")).status_code == 403
    assert (await guest_client.get("/candidates?archived=true")).status_code == 403


async def test_chat_refuses_without_an_llm(client, monkeypatch):
    monkeypatch.setattr(config, "LLM_ENABLED", False)
    response = await client.post(
        "/candidates/chat", json={"messages": [{"role": "user", "content": "QA in Casablanca"}]}
    )
    assert response.status_code == 503
    assert "LLM_ENABLED" in response.json()["detail"]


async def test_chat_returns_a_reply_and_editable_filters(client, monkeypatch):
    monkeypatch.setattr(config, "LLM_ENABLED", True)

    async def fake_chat_search(messages, filters):
        assert messages[-1] == {"role": "user", "content": "ISTQB in Morocco"}
        return "Searching Morocco.", {"country": "Morocco", "skills": ["ISTQB"]}

    async def fake_summarize(candidates, query, filters):
        return "Found 0 candidates."

    monkeypatch.setattr(candidates, "chat_search", fake_chat_search)
    monkeypatch.setattr(candidates, "summarize_results", fake_summarize)
    response = await client.post(
        "/candidates/chat", json={"messages": [{"role": "user", "content": "ISTQB in Morocco"}]}
    )
    assert response.status_code == 200
    data = response.json()
    assert data["reply"] == "Searching Morocco."
    assert data["filters"] == {"country": "Morocco", "skills": ["ISTQB"]}
    assert "candidates" in data
    assert "summary" in data
    assert "total" in data


async def test_chat_needs_ai_search(guest_client, monkeypatch):
    monkeypatch.setattr(config, "LLM_ENABLED", True)
    response = await guest_client.post(
        "/candidates/chat", json={"messages": [{"role": "user", "content": "QA in Casablanca"}]}
    )
    assert response.status_code == 403


async def test_reextract_requeues_the_document(client, db):
    oid = ObjectId()
    await db.documents.insert_one({"_id": oid, "status": "done", "sha256": "abc"})

    response = await client.post(f"/candidates/{oid}/reextract")

    assert response.status_code == 200
    stored = await db.documents.find_one({"_id": oid})
    assert stored["status"] == "queued"
    assert stored["reextract"] is True


async def test_reextract_refuses_an_unknown_document(client):
    response = await client.post(f"/candidates/{ObjectId()}/reextract")
    assert response.status_code == 404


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


async def test_workflow_stats_counts_documents_candidates_and_durations(client, db):
    now = datetime.now(UTC)
    await db.documents.insert_one({"status": "done", "created_at": now})
    await db.documents.insert_one({"status": "done", "created_at": now})
    await db.documents.insert_one({"status": "needs_ocr", "created_at": now})
    await db.documents.insert_one({"status": "done", "created_at": now, "archived": True})
    await db.candidates.insert_one({"full_name": "Jane"})
    await db.workflow_logs.insert_one(
        {"step": "convert", "status": "done", "duration_ms": 100, "at": now}
    )
    await db.workflow_logs.insert_one(
        {"step": "convert", "status": "done", "duration_ms": 300, "at": now}
    )
    await db.workflow_logs.insert_one(
        {"step": "extract", "status": "failed", "duration_ms": None, "at": now, "error": "boom"}
    )

    body = (await client.get("/workflow/stats")).json()

    assert body["documents"]["total"] == 3  # archived docs stay out
    assert body["documents"]["by_status"]["done"] == 2
    assert body["candidates"] == 1
    assert body["events"] == 3
    assert body["failures"] == 1
    assert body["avg_duration_ms"] == {"convert": 200}


async def test_workflow_logs_filter_by_document_newest_first(admin_client, db):
    oid = ObjectId()
    other = ObjectId()
    older = datetime(2026, 1, 1, tzinfo=UTC)
    newer = datetime(2026, 1, 2, tzinfo=UTC)
    await db.workflow_logs.insert_one(
        {"document_id": oid, "pipeline": "worker", "step": "convert", "status": "done", "at": older}
    )
    await db.workflow_logs.insert_one(
        {"document_id": oid, "pipeline": "worker", "step": "extract", "status": "done", "at": newer}
    )
    await db.workflow_logs.insert_one(
        {"document_id": other, "pipeline": "api", "step": "queued", "status": "done", "at": newer}
    )

    logs = (await admin_client.get(f"/workflow/logs?document_id={oid}")).json()

    assert [entry["step"] for entry in logs] == ["extract", "convert"]
    assert logs[0]["document_id"] == str(oid)
    assert "_id" not in logs[0]
    assert (await admin_client.get("/workflow/logs")).json().__len__() == 3
    assert (await admin_client.get("/workflow/logs?document_id=nope")).status_code == 404


async def test_workflow_logs_are_admin_only(client, guest_client, admin_client, db):
    await db.workflow_logs.insert_one({"step": "convert", "status": "done", "at": datetime.now(UTC)})
    assert (await client.get("/workflow/logs")).status_code == 403
    assert (await guest_client.get("/workflow/logs")).status_code == 403
    assert (await admin_client.get("/workflow/logs")).status_code == 200
    # The dashboard reads stats for every signed-in role.
    assert (await client.get("/workflow/stats")).status_code == 200


async def test_upload_sets_a_retention_deadline(client, db):
    body = (await _upload(client)).json()

    retention = datetime.fromisoformat(body["retention_until"]).replace(tzinfo=UTC)
    created = db.documents.docs[0]["created_at"]
    assert (retention - created).days == config.RETENTION_DAYS


async def test_erase_candidate_leaves_no_record_or_cv_file(admin_client, db, tmp_path):
    created = (await _upload(admin_client)).json()
    doc_id = created["id"]
    oid = ObjectId(doc_id)
    sha = db.documents.docs[0]["sha256"]
    upload_pdf = Path(db.documents.docs[0]["storage_ref"])

    md_backup = Path(config.MD_BACKUP_DIR) / f"{sha}.md"
    md_backup.parent.mkdir(parents=True, exist_ok=True)
    md_backup.write_text("cv text", encoding="utf-8")
    batch_md = tmp_path / "markdown" / f"{sha}.md"
    batch_md.parent.mkdir(parents=True, exist_ok=True)
    batch_md.write_text("cv text", encoding="utf-8")
    archived_pdf = Path(config.ARCHIVE_DIR) / f"{sha}.pdf"
    archived_pdf.parent.mkdir(parents=True, exist_ok=True)
    archived_pdf.write_bytes(PDF)

    await db.documents.update_one(
        {"_id": oid},
        {"$set": {"md_backup_ref": str(md_backup), "md_storage_ref": str(batch_md)}},
    )
    await db.candidates.insert_one({"document_id": oid, "archived": True})
    await db.candidate_profiles.insert_one({"document_id": oid, "archived": True})
    await db.workflow_logs.insert_one(
        {"document_id": oid, "pipeline": "worker", "step": "convert", "status": "done"}
    )

    response = await admin_client.delete(f"/candidates/{doc_id}/erase")

    assert response.status_code == 200
    assert response.json() == {"document_id": doc_id, "erased": True}
    assert db.documents.docs == []
    assert db.candidates.docs == []
    assert db.candidate_profiles.docs == []
    assert db.workflow_logs.docs == []
    assert not upload_pdf.exists()
    assert not md_backup.exists()
    assert not batch_md.exists()
    assert not archived_pdf.exists()


async def test_erase_unknown_candidate_is_404(admin_client):
    assert (await admin_client.delete(f"/candidates/{ObjectId()}/erase")).status_code == 404
    assert (await admin_client.delete("/candidates/nope/erase")).status_code == 404


async def test_requires_auth(anonymous_client):
    response = await anonymous_client.get("/documents")
    assert response.status_code == 401
    assert response.json() == {"detail": "Not authenticated"}


async def test_health_stays_public(anonymous_client):
    assert (await anonymous_client.get("/health")).status_code == 200


async def test_login_rejects_wrong_password(anonymous_client):
    response = await anonymous_client.post(
        "/auth/login", json={"username": "tester", "password": "wrong"}
    )
    assert response.status_code == 401


async def test_login_me_and_logout(anonymous_client):
    login = await anonymous_client.post(
        "/auth/login", json={"username": "tester", "password": "secret"}
    )
    assert login.status_code == 200
    assert login.json() == {"username": "tester", "role": "recruiter"}
    assert login.cookies["rhai_session"]

    assert (await anonymous_client.get("/auth/me")).json() == {
        "username": "tester",
        "role": "recruiter",
        "permissions": ["view", "view_pii", "edit", "upload", "ai_search"],
    }

    assert (await anonymous_client.post("/auth/logout")).status_code == 200
    assert (await anonymous_client.get("/auth/me")).status_code == 401


async def test_bearer_token_also_authenticates(anonymous_client):
    login = await anonymous_client.post(
        "/auth/login", json={"username": "tester", "password": "secret"}
    )
    token = login.cookies["rhai_session"]
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as bare:
        response = await bare.get("/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert response.json() == {
        "username": "tester",
        "role": "recruiter",
        "permissions": ["view", "view_pii", "edit", "upload", "ai_search"],
    }


async def test_guest_sees_masked_contact_details(guest_client, db):
    document_id = ObjectId()
    await db.candidates.insert_one(
        {
            "document_id": document_id,
            "full_name": "Jane Doe",
            "email": "jane.doe@example.com",
            "experiences": [],
        }
    )
    await db.candidate_profiles.insert_one(
        {
            "document_id": document_id,
            "full_name": "Jane Doe",
            "contact": {"email": "jane.doe@example.com", "phone": "+212610061591"},
            "summary": "Reach me at jane.doe@example.com or +212 6 10 06 15 91",
            "work_experience": [
                {"job_title": "Dev", "company": "Acme", "responsibilities": ["Call 0610061591"]}
            ],
        }
    )

    listing = (await guest_client.get("/candidates")).json()
    assert listing["items"][0]["email"] == "j***@***.com"

    profile = (await guest_client.get(f"/candidates/{document_id}/profile")).json()
    assert profile["contact"]["email"] == "j***@***.com"
    assert "+212610061591" not in str(profile)
    assert "jane.doe@example.com" not in str(profile)
    assert "0610061591" not in str(profile)


async def test_recruiter_sees_real_contact_details(client, db):
    document_id = ObjectId()
    await db.candidates.insert_one(
        {
            "document_id": document_id,
            "full_name": "Jane Doe",
            "email": "jane.doe@example.com",
            "experiences": [],
        }
    )
    listing = (await client.get("/candidates")).json()
    assert listing["items"][0]["email"] == "jane.doe@example.com"


async def test_guest_cannot_probe_contact_filters(guest_client, db):
    await db.candidates.insert_one({"document_id": "1", "email": "jane@x.com", "experiences": []})
    assert (await guest_client.get("/candidates?email=jane")).status_code == 403
    assert (await guest_client.get("/candidates?phone=0610")).status_code == 403
    # `q` must not match the email either.
    assert (await guest_client.get("/candidates?q=jane@x.com")).json()["total"] == 0


async def test_guest_is_read_only(guest_client, db):
    document_id = ObjectId()
    await db.candidates.insert_one(
        {"document_id": document_id, "full_name": "Jane", "experiences": []}
    )
    assert (await _upload(guest_client)).status_code == 403
    assert (
        await guest_client.put(f"/candidates/{document_id}/profile", json={})
    ).status_code == 403
    assert (
        await guest_client.patch(
            f"/candidates/{document_id}/favorite", json={"favorite": True}
        )
    ).status_code == 403
    assert (await guest_client.delete(f"/candidates/{document_id}")).status_code == 403
    assert (await guest_client.delete(f"/candidates/{document_id}/erase")).status_code == 403


async def test_guest_cannot_download_the_pdf(guest_client, db, tmp_path):
    pdf = tmp_path / "cv.pdf"
    pdf.write_bytes(PDF)
    doc = await db.documents.insert_one(
        {"status": "done", "original_filename": "jane-doe.pdf", "storage_ref": str(pdf)}
    )
    response = await guest_client.get(f"/documents/{doc.inserted_id}/download")
    assert response.status_code == 403
    listing = (await guest_client.get("/documents")).json()
    assert listing[0]["original_filename"] is None


async def test_only_admin_can_erase(guest_client, client, admin_client, db):
    document_id = ObjectId()
    await db.candidates.insert_one({"document_id": document_id, "experiences": []})
    assert (await client.delete(f"/candidates/{document_id}/erase")).status_code == 403
    assert (await admin_client.delete(f"/candidates/{document_id}/erase")).status_code == 200


async def test_users_are_admin_only(client, guest_client):
    assert (await client.get("/users")).status_code == 403
    assert (await guest_client.get("/users")).status_code == 403


async def test_admin_lists_users_without_hashes(admin_client):
    response = await admin_client.get("/users")
    assert response.status_code == 200
    body = response.json()
    assert [user["username"] for user in body] == ["boss", "guest", "tester"]
    assert {user["role"] for user in body} == {"admin", "guest", "recruiter"}
    assert all("password_hash" not in user for user in body)


async def test_admin_creates_and_updates_a_user(admin_client):
    created = await admin_client.post(
        "/users", json={"username": "new", "password": "longenough", "role": "guest"}
    )
    assert created.status_code == 201
    assert created.json()["role"] == "guest"

    duplicate = await admin_client.post(
        "/users", json={"username": "new", "password": "longenough"}
    )
    assert duplicate.status_code == 409

    patched = await admin_client.patch(
        "/users/new", json={"role": "recruiter", "password": "another-one"}
    )
    assert patched.status_code == 200
    assert patched.json()["role"] == "recruiter"

    # Logging in as the new account replaces this client's cookie, so do it last.
    login = await admin_client.post(
        "/auth/login", json={"username": "new", "password": "another-one"}
    )
    assert login.status_code == 200
    assert login.json()["role"] == "recruiter"


async def test_user_validation_and_unknown_targets(admin_client):
    bad_role = await admin_client.post(
        "/users", json={"username": "x", "password": "longenough", "role": "owner"}
    )
    assert bad_role.status_code == 422
    short = await admin_client.post("/users", json={"username": "x", "password": "short"})
    assert short.status_code == 422
    blank = await admin_client.post("/users", json={"username": "  ", "password": "longenough"})
    assert blank.status_code == 422
    assert (await admin_client.patch("/users/nobody", json={"role": "guest"})).status_code == 404
    assert (await admin_client.patch("/users/tester", json={})).status_code == 400
    # The signed-in admin cannot demote themselves out of user management.
    assert (await admin_client.patch("/users/boss", json={"role": "guest"})).status_code == 400


async def test_admin_deletes_users_but_not_self(admin_client, db):
    assert (await admin_client.delete("/users/boss")).status_code == 400
    assert (await admin_client.delete("/users/nobody")).status_code == 404
    assert (await admin_client.delete("/users/guest")).status_code == 200
    assert await db.users.find_one({"username": "guest"}) is None


async def test_roles_are_admin_only(client, guest_client):
    assert (await client.get("/roles")).status_code == 403
    assert (await guest_client.get("/roles")).status_code == 403


async def test_admin_lists_builtin_roles(admin_client):
    response = await admin_client.get("/roles")
    assert response.status_code == 200
    body = response.json()
    assert [role["name"] for role in body] == ["admin", "recruiter", "guest"]
    assert body[0]["permissions"] == [
        "view",
        "view_pii",
        "edit",
        "upload",
        "erase",
        "view_archived",
        "view_workflow",
        "ai_search",
        "manage_users",
    ]
    assert body[1]["permissions"] == ["view", "view_pii", "edit", "upload", "ai_search"]
    assert body[2]["permissions"] == ["view"]
    assert all(role["builtin"] for role in body)


async def test_admin_creates_a_custom_role_and_assigns_it(admin_client):
    created = await admin_client.post(
        "/roles", json={"name": "Auditor", "permissions": ["view_pii", "view"]}
    )
    assert created.status_code == 201
    assert created.json() == {
        "name": "auditor",
        "permissions": ["view", "view_pii"],
        "builtin": False,
    }
    duplicate = await admin_client.post("/roles", json={"name": "auditor", "permissions": []})
    assert duplicate.status_code == 409

    user = await admin_client.post(
        "/users", json={"username": "aud", "password": "longenough", "role": "auditor"}
    )
    assert user.status_code == 201

    # Logging in as the new account replaces this client's cookie, so do it last.
    login = await admin_client.post(
        "/auth/login", json={"username": "aud", "password": "longenough"}
    )
    assert login.status_code == 200
    me = (await admin_client.get("/auth/me")).json()
    assert me["role"] == "auditor"
    assert me["permissions"] == ["view", "view_pii"]


async def test_role_edits_apply_at_next_login(admin_client):
    patched = await admin_client.patch("/roles/recruiter", json={"permissions": ["view"]})
    assert patched.status_code == 200
    assert patched.json()["permissions"] == ["view"]

    login = await admin_client.post(
        "/auth/login", json={"username": "tester", "password": "secret"}
    )
    assert login.status_code == 200
    me = (await admin_client.get("/auth/me")).json()
    assert me["permissions"] == ["view"]
    favorite = await admin_client.patch(
        f"/candidates/{ObjectId()}/favorite", json={"favorite": True}
    )
    assert favorite.status_code == 403


async def test_role_edit_forces_affected_users_to_sign_in_again(client, admin_client):
    assert (await client.get("/auth/me")).status_code == 200
    patched = await admin_client.patch("/roles/recruiter", json={"permissions": ["view"]})
    assert patched.status_code == 200
    assert (await client.get("/auth/me")).status_code == 401

    login = await client.post(
        "/auth/login", json={"username": "tester", "password": "secret"}
    )
    assert login.status_code == 200
    assert (await client.get("/auth/me")).json()["permissions"] == ["view"]


async def test_saving_unchanged_role_permissions_keeps_sessions(client, admin_client):
    assert (await client.get("/auth/me")).status_code == 200
    unchanged = next(
        role["permissions"]
        for role in (await admin_client.get("/roles")).json()
        if role["name"] == "recruiter"
    )
    assert (
        await admin_client.patch("/roles/recruiter", json={"permissions": unchanged})
    ).status_code == 200
    assert (await client.get("/auth/me")).status_code == 200


async def test_user_edit_forces_that_user_to_sign_in_again(client, admin_client):
    assert (await client.get("/auth/me")).status_code == 200
    patched = await admin_client.patch(
        "/users/tester", json={"password": "new-password"}
    )
    assert patched.status_code == 200
    assert (await client.get("/auth/me")).status_code == 401

    login = await client.post(
        "/auth/login", json={"username": "tester", "password": "new-password"}
    )
    assert login.status_code == 200


async def test_deleted_user_session_is_rejected(guest_client, admin_client):
    assert (await guest_client.get("/auth/me")).status_code == 200
    assert (await admin_client.delete("/users/guest")).status_code == 200
    assert (await guest_client.get("/auth/me")).status_code == 401


async def test_role_guards_and_validation(admin_client, db):
    assert (await admin_client.patch("/roles/admin", json={"permissions": ["view"]})).status_code == 400
    assert (await admin_client.delete("/roles/admin")).status_code == 400
    assert (await admin_client.delete("/roles/nobody")).status_code == 404
    assert (
        await admin_client.post("/roles", json={"name": "x", "permissions": ["fly"]})
    ).status_code == 422
    assert (
        await admin_client.post("/roles", json={"name": "Bad Name", "permissions": []})
    ).status_code == 422

    await admin_client.post("/roles", json={"name": "temp", "permissions": ["view"]})
    await db.users.insert_one({"username": "temp-user", "password_hash": "x", "role": "temp"})
    assert (await admin_client.delete("/roles/temp")).status_code == 400
    await db.users.delete_one({"username": "temp-user"})
    assert (await admin_client.delete("/roles/temp")).status_code == 200



async def test_audit_logs_are_admin_only(client, admin_client):
    assert (await client.get("/audit/logs")).status_code == 403
    assert (await admin_client.get("/audit/logs")).status_code == 200


async def test_audit_records_mutations_and_logins(admin_client):
    await _upload(admin_client)
    entries = (await admin_client.get("/audit/logs")).json()
    actions = {
        (entry["method"], entry["path"], entry["status"], entry["username"], entry["role"])
        for entry in entries
    }
    assert ("POST", "/documents", 202, "boss", "admin") in actions
    assert ("POST", "/auth/login", 200, "boss", "admin") in actions


async def test_failed_login_is_audited(anonymous_client, db):
    response = await anonymous_client.post(
        "/auth/login", json={"username": "tester", "password": "wrong"}
    )
    assert response.status_code == 401
    entry = db.audit_logs.docs[-1]
    assert (entry["username"], entry["role"], entry["status"]) == ("tester", None, 401)


async def test_reads_are_audited(client, db):
    before = len(db.audit_logs.docs)
    assert (await client.get("/candidates")).status_code == 200
    assert len(db.audit_logs.docs) == before + 1
    entry = db.audit_logs.docs[-1]
    assert (entry["method"], entry["path"], entry["username"]) == (
        "GET",
        "/candidates",
        "tester",
    )


async def test_session_probe_and_upload_poll_are_not_audited(client, db):
    before = len(db.audit_logs.docs)
    assert (await client.get("/auth/me")).status_code == 200
    assert (await client.get("/documents/000000000000000000000000")).status_code == 404
    assert len(db.audit_logs.docs) == before


async def test_audit_page_does_not_audit_itself(admin_client, db):
    before = len(db.audit_logs.docs)
    assert (await admin_client.get("/audit/logs")).status_code == 200
    assert len(db.audit_logs.docs) == before
