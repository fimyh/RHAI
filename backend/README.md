# RHAI backend

CV ingestion service: upload a PDF → convert it to markdown → extract a structured candidate profile
→ store in MongoDB. The API returns `202` immediately; a separate worker process converts and then
finishes the job by extracting and storing the candidate.

**Current phase:** upload, dedupe, queue, `markitdown` conversion, `.md` backup and LLM-assisted
extraction to `candidates` plus the richer `candidate_profiles` collection all work end to end in the
worker. Ollama is the default provider, OpenRouter is switchable by env, and a failed LLM call falls
back to the offline parser. Scanned PDFs get a local OCR fallback (`OCR_ENABLED=true`, `--extra ocr`);
otherwise `needs_ocr` documents are left alone. The API also serves
document listing/download, paginated candidate search (including archived records), reduced-profile
read/edit, favorites, RH feedback and soft-archive; JWT-cookie auth with `admin`/`recruiter`/`guest`
roles and CI exist (guest is read-only and PII-masked).

## Stack

| Layer | Choice |
|---|---|
| Language / env | Python 3.14.3 (`.python-version`: 3.14; `requires-python >=3.14`), **uv only** — no pip / requirements.txt |
| API | FastAPI 0.165.0, Uvicorn 0.54.0, Pydantic 2.14.4, python-multipart 0.0.34 |
| Database | MongoDB, PyMongo 4.20.2 `AsyncMongoClient` — Motor is deprecated, do not use it |
| PDF → markdown | `markitdown[pdf]` 0.1.9 (pdfminer.six 20260107 installed) |
| Extraction | LLM over OpenAI-compatible `/chat/completions` via httpx 0.28.1 (Ollama / OpenRouter), JSON validated into `CVProfile`; offline parser fallback |
| Auth | PyJWT 2.15 (HS256), PBKDF2 password hashes (stdlib), HttpOnly cookie |
| Tests | pytest 9.2.0, pytest-asyncio 1.5.0, httpx 0.28.1 (ASGITransport + mocked LLM) |
| Dev launchers | Windows `.bat` scripts + local MongoDB install, no Docker |
| Lockfile | `uv.lock` |

## Project graph

```mermaid
flowchart TD
    subgraph API["API process — uvicorn app.main:app"]
        Main["app.main:app<br/>/health, lifespan → indexes"]
        Routes["app.routers.documents<br/>POST/GET /documents · GET /{id} · GET /{id}/download"]
        Main --> Routes
    end

    subgraph Worker["Worker process — python -m app.worker"]
        Claim["claim queued / requeue stale"]
        Conv["app.converter<br/>MarkItDownConverter · looks_scanned()"]
        Backup["app.md_backup<br/>extracted_md/&lt;sha256&gt;.md"]
        Extract["app.extraction<br/>LLM JSON → CVProfile · local fallback"]
        Claim --> Conv --> Backup --> Extract
    end

    ExtractScript["scripts.extract_candidates<br/>manual backfill of converted docs"]

    Client[Client / curl.exe] --> Routes
    Routes -->|202 + save raw PDF| Files[("data/uploads/*.pdf")]
    Routes -->|queued document| Mongo[("MongoDB: rhai")]
    Claim <-->|status + claimed_at| Mongo
    Conv -->|markdown| Mongo
    Backup -->|md_backup_ref| Mongo
    Extract -->|candidate| Mongo
    ExtractScript -.->|backfill| Extract
    Mongo --> Docs[("documents")]
    Mongo --> Cands[("candidates")]
    Config["app.config<br/>MONGO_URL · MONGO_DB · UPLOAD_DIR · MAX_UPLOAD_BYTES"] -.-> Main
    Config -.-> Claim
    Db["app.db<br/>AsyncMongoClient + ensure_indexes()"] -.-> Main
    Db -.-> Claim
```

The API and worker are separate processes; `app.config` and `app.db` are shared by both, and MongoDB
is the only hand-off point. The extraction script is an optional backfill, not part of the automatic
path.

## Prerequisites

- Python 3.14 and `uv` on PATH (the root `start.bat` checks for uv).
- MongoDB listening on `127.0.0.1:27017`. The dev flow uses the local install
  `F:\MongoDB\mongodb\bin\mongod.exe` with data at `F:\MongoDB\data`; the root `start.bat` starts it if
  the port is closed, otherwise it reuses the existing listener. Do not add a compose file binding
  27017 — it would silently serve a different database than the app.
- Windows for `start.bat`. Elsewhere, run the two `uv run` commands manually.

## Setup and environment

```powershell
uv sync   # after pulling
```

Copy `.env.example` to `.env` and fill in what you need. `app/config.py` loads `.env` at startup
(`KEY=VALUE`, `#` comments, shell variables win) and then reads the environment with these defaults:

| Var | Default | Purpose |
|---|---|---|
| `MONGO_URL` | `mongodb://localhost:27017` | PyMongo connection string |
| `MONGO_DB` | `rhai` | Database name |
| `UPLOAD_DIR` | `data/uploads` | Local PDF storage |
| `MAX_UPLOAD_BYTES` | `10485760` (10 MiB) | Upload cap |
| `MD_BACKUP_DIR` | `extracted_md` | `.md` backup dir, relative to `backend/` |
| `ARCHIVE_DIR` | `archive` | Where soft-removed PDFs and `.md` files are moved, relative to `backend/` |
| `RETENTION_DAYS` | `730` (≈24 months) | `documents.retention_until` set at upload; nothing auto-purges |
| `LLM_ENABLED` | `false` | Set `true` to use the LLM extractor; otherwise the offline parser runs |
| `LLM_PROVIDER` | `ollama` | `ollama` or `openrouter` |
| `LLM_MODEL` | `llama3.1` | Model name sent to the provider |
| `OLLAMA_URL` | `http://localhost:11434` | Ollama base URL (`/v1/chat/completions` appended) |
| `OPENROUTER_URL` | `https://openrouter.ai/api/v1` | OpenRouter base URL (`/chat/completions` appended) |
| `OPENROUTER_API_KEY` | empty | Secret, sent only as a Bearer header, never logged |
| `LLM_TIMEOUT_SECONDS` / `LLM_MAX_TOKENS` / `LLM_TEMPERATURE` | `60` / `4096` / `0` | LLM call settings |
| `LLM_PROMPT_VERSION` | `cv-json-v5` | Stored in `candidates.prompt_version`; bump when the prompt changes |

Override in the shell before launching, e.g. `$env:LLM_ENABLED = "true"; $env:LLM_PROVIDER = "openrouter"`. Keep real secrets in `.env` (gitignored); shell values always win over the file. Indexes are created at
API startup (`app.main.lifespan`) and at worker startup.

## Run

```powershell
..\start.bat   # repo-root script: mongod (if needed) + worker + API (:8000) + frontend (:3000)
```

Backend-only, two terminals:

```powershell
uv run python -m app.worker
uv run uvicorn app.main:app --reload
```

API: `http://127.0.0.1:8000`, interactive docs: `/docs`, OpenAPI JSON: `/openapi.json`.
**The worker must be running** — without it uploads stay `queued` forever. Close the worker, API and
frontend windows to stop.

## Actions / commands

| Command | What it does |
|---|---|
| `uv sync` | Install/sync the locked environment |
| `..\start.bat` | Full local dev stack, including frontend |
| `uv run uvicorn app.main:app --reload` | API only |
| `uv run python -m app.worker` | Worker: convert → extract → store candidate |
| `uv run pytest` | Full suite (110 tests); no Mongo needed |
| `uv run pytest tests/test_converter.py` | One file |
| `uv run pytest tests/test_api.py::test_health` | One test |
| `uv run python -m scripts.create_user <user> <password> [--role admin\|recruiter\|guest]` | Create or reset a login; needs Mongo |
| `uv run python -m scripts.seed` | 100 dummy candidates + documents; needs Mongo |
| `uv run python -m scripts.process_pdfs` | Manual: one pass over `data/uploads`; needs Mongo |
| `uv run python -m scripts.process_pdfs --interval 300` | Scheduled: repeat every 300s until Ctrl+C |
| `uv run python -m scripts.extract_candidates` | Backfill: one pass over leftover `converted` docs |
| `uv run python -m scripts.extract_candidates --interval 300` | Backfill: repeat every 300s until Ctrl+C |
| `uv run python -m scripts.extract_candidates --force` | Re-extract `done` docs; updates existing candidates/profiles in place (no delete/insert) |
| `uv add "markitdown[pdf]"` | Add a dependency; quote extras |

Seed is idempotent: it deletes previous rows with `source="seed"` first, then inserts 100 fresh ones,
all validated against the real `CVProfile` contract.

Batch workflow: `scripts/process_pdfs.py` scans `data/uploads` sequentially, dedupes by SHA-256,
reuses stored markdown instead of re-converting, writes `data/markdown/<sha256>.md` atomically, and
records `discovered`/`convert`/`md_saved`/`db_stored` status in `documents.steps`. A failed file is
recorded and the loop continues; each file takes one DB write. No args = one manual pass;
`--interval SECONDS` = scheduled mode that reuses the DB client/converter across passes until Ctrl+C.

## HTTP API

| Method | Path | Result |
|---|---|---|
| `POST` | `/auth/login` | `{username, password}` → sets the `rhai_session` JWT cookie; `401` on bad credentials |
| `GET` | `/auth/me` | `{username, role}` for the current cookie/bearer; `401` when unauthenticated |
| `POST` | `/auth/logout` | Clears the session cookie |
| `GET` | `/health` | `200 {"status":"ok"}` (public) |
| `POST` | `/documents` | `202` with `{id, status, ...}` when queued, `200` when the same SHA-256 already exists; `413` over the size cap, `415` if bytes do not start with `%PDF-` |
| `GET` | `/documents` | Newest 100 active documents, each with `retention_until` |
| `GET` | `/documents/{id}` | `200` with status and `tokens_used` (LLM total tokens, `0` offline), or `404` for an invalid/unknown ObjectId |
| `GET` | `/documents/{id}/download` | Streams the stored PDF as an attachment; `404` if the file is missing |
| `GET` | `/candidates` | Paginated list, every criterion AND-ed: `q,name,email,phone,skills(repeatable = must have all),company,role,school,degree,language,certification,city,country,summary,source_language,extraction_model,judgment,notes,min_rating,max_rating,min_quality,max_quality,imported_from,imported_to,favorite,archived,page,page_size` (built by `_filter_query`; `archived=true` lists soft-removed ones) |
| `POST` | `/candidates/chat` | `{messages, filters}` → `{reply, filters}`: one LLM prompt (`app/nl_filters.py`) keeps the conversational filters, sanitized; runs no search. Needs `ai_search`; `503` when `LLM_ENABLED=false`, `502` on a provider error |
| `GET` / `PUT` | `/candidates/{document_id}/profile` | Reduced profile view / edit it in place in both collections |
| `PATCH` | `/candidates/{document_id}/favorite` | `{favorite: bool}`, persisted on the candidate |
| `PATCH` | `/candidates/{document_id}/feedback` | `{felt_experience, rh_judgment, rh_rating}` (0–10), RH notes on the candidate |
| `DELETE` | `/candidates/{document_id}` | Soft remove: tag records `archived`, move PDF + `.md` to `archive/` |
| `DELETE` | `/candidates/{document_id}/erase` | Hard remove: delete all three records + `workflow_logs` and every PDF/markdown copy (upload, `extracted_md/`, batch markdown, `archive/`) |
| `GET` | `/workflow/logs` | Newest workflow events; `document_id=` filters, `limit=` caps the page (default 50, max 500) |
| `GET` | `/workflow/stats` | Live counts by document status, active candidates, event/failure totals, average `convert`/`extract` duration |
| `GET` | `/audit/logs` | Newest signed-in user actions, reads included (`at`, `username`, `role`, `method`, `path`, `status`, `ip`); `username=` filters, `limit=` defaults 100 (max 500). Needs `manage_users`; `/auth/me`, the upload status poll and this endpoint itself are not recorded |
| `GET` | `/docs`, `/redoc`, `/openapi.json` | FastAPI-generated docs |

Every route except `/health`, `/auth/login`, `/docs`, `/redoc` and `/openapi.json` requires the
`rhai_session` cookie (or `Authorization: Bearer <token>`) and answers `401` without it.

Uploads are deduplicated by SHA-256 of the bytes: sending the same PDF again returns the existing
document. Filename and content-type are not trusted — validation is by magic bytes. Status on the
document is the queue; there is no jobs collection.

Example (use `curl.exe` in PowerShell; bare `curl` is an alias for `Invoke-WebRequest`):

```powershell
curl.exe -F "file=@tests/fixtures/sample.pdf" http://127.0.0.1:8000/documents
curl.exe http://127.0.0.1:8000/documents/<id>
```

## Pipeline

```text
POST /documents (202, status=queued, raw PDF saved)
        ↓ worker claims oldest queued doc (attempts += 1, claimed_at set)
   converting
        ↓ markitdown in a worker thread → markdown stored on the document
        ↓ atomic backup → extracted_md/<sha256>.md (md_backup_ref + step)
   converted ── or ── needs_ocr  (<200 chars extracted and OCR off/failed)
        ↓ same worker pass: LLM JSON → CVProfile (local parser if LLM fails) → candidate
   extracting → done (candidate written)   |   failures → failed (error stored)
```

- The worker requeues `converting` docs older than 10 minutes on startup and every 60 seconds; a
  crashed worker no longer needs a manual restart to free stuck documents.
- Conversion errors are terminal: status `failed` with an error string, no retries yet (`shortcut:`
  in `app/worker.py`).
- `needs_ocr` documents are left alone unless `OCR_ENABLED=true` (optional extra): `app/ocr.py`
  renders the pages with `pypdfium2` and reads them with RapidOCR locally, and the recovered text
  replaces the markdown before extraction. `markitdown` itself does not OCR. `looks_scanned()` uses a
  200-character threshold and must be calibrated on the client's real CVs. Turning OCR on later does
  not need new uploads: `uv run python -m scripts.process_pdfs` re-reads every stored document whose
  text is short and leaves the readable ones skipped.
- Both the raw PDF (`storage_ref`) and the `markdown` are kept, so re-extraction never re-converts.
- Extraction runs in the same worker pass that produced `converted`. A document only sits in
  `converted` briefly; if the worker crashes in that window, `scripts.extract_candidates.py` backfills
  leftover `converted` docs and skips anything that already has a candidate.
- Extraction is LLM-first when `LLM_ENABLED=true`: `LLMCVExtractor` asks Ollama/OpenRouter for JSON
  matching `CVProfile.model_json_schema()` (including all CV sections: contact, profile,
  experience, education, certifications, languages and skills), then validates with
  `CVProfile.model_validate`. A failed LLM call falls back to `LocalMarkdownExtractor`, and
  `candidates.extraction_model` records which extractor actually ran. Unknown fields stay `None`;
  no CV text is logged. Use `--force` to refresh older candidates in place after a prompt change;
  it preserves `_id`, `document_id` and `created_at`.
- OpenRouter requests send `reasoning: {"effort": "none"}`: its models otherwise spend the whole
  token budget thinking and reply with an empty body (the extractor then raises "model returned no
  content" and the offline parser takes over).
- Both collections store the canonical country in English (`Maroc` → `Morocco`) through
  `canonical_country` in `app/extraction.py` — applied by `clean_profile` on write and by the
  `country=` filter on read. `is_current` is always a boolean (a job with an end date is not current).
- Every converted document gets an atomic `extracted_md/<sha256>.md` backup. It is independent of
  extraction success and distinct from the batch-only `data/markdown/<sha256>.md` copy.
- The offline parser (`local-markdown-v4`, used when `LLM_ENABLED=false`) reads header fields in
  French and English: birth date, age, marital status, city/country and `source_language`. It cannot
  read multi-column table CVs — experiences, skills and education stay empty for those; use
  `LLM_ENABLED=true` for full extraction.
- Every extraction is cleaned before it is stored (`clean_profile` in `app/extraction.py`): bullet
  marks, `@Certified` badges, standalone level qualifiers ("de premier niveau"), one-word action
  verbs ("Analyser") and sentence fragments are dropped, and a value the CV split across table cells
  is merged back. The LLM prompt (`cv-json-v5`) states the same rules.
- `scripts/extract_candidates.py --force` refreshes every `done` document in one pass.
- The worker does not hot-reload: restart `uv run python -m app.worker` after changing `app/` or
  `scripts/`. The API (`uvicorn --reload`) reloads by itself.

## Data

MongoDB database `rhai` (env `MONGO_DB`), seven collections:

- `documents`: unique `sha256`, status/`claimed_at` queue, `storage_ref`, `markdown`,
  `md_backup_ref`, `md_storage_ref`, `steps` (including `md_backup_saved`), `attempts`, `error`,
  `converter`, timestamps.
- `candidates`: one per document (`document_id` unique), embedded experiences/education/languages
  mirroring `CVProfile` — including the `quality` sub-document (`score`, `verdict`, `gaps`, `flags`)
  the LLM returns in that same call — plus `favorite`, the RH feedback fields and `archived`. Written
  by the worker (or the backfill script) after extraction.
- `candidate_profiles`: one per document (`document_id` unique), richer nested projection from the
  same extraction: name parts, DOB/age/marital status, `contact`, `work_experience`, skills and
  extraction metadata. Built by `app/profiles.py`; no second LLM call.
- `workflow_logs`: one append-only event per workflow step (`queued`, `converting`, `convert`,
  `md_backup_saved`, `extract`, `candidate_saved`, `profile_saved`, final `status`), with `pipeline`,
  `at`, `duration_ms` and optional error/path/reason for metrics.
- `users`: login records — unique `username`, PBKDF2 `password_hash`, `role`, timestamps.
- `roles`: admin-managed permission sets — unique `name`, `permissions[]`, `builtin`; the three
  built-ins are seeded at startup without overwriting edits.
- `audit_logs`: append-only user actions — `at`, `username`, `role`, `method`, `path`, `status`,
  `ip`. Written by the auth middleware and login route; query strings and bodies are never stored.

Indexes created at startup: `documents.sha256` (unique), `documents.{status, created_at}`,
`candidates.document_id` (unique), `candidates.email`, `candidates.skills`,
`candidate_profiles.document_id` (unique), `candidate_profiles.contact.email`,
`candidate_profiles.skills`, `candidate_profiles.work_experience.company`,
`workflow_logs.{document_id, pipeline, step, at}` (unique), `workflow_logs.{step, status, at}`,
`users.username` (unique), `roles.name` (unique), `audit_logs.at` (newest first).
Full schema and design rationale: `docs/database.md`.

## Tests

- `uv run pytest` — 145 tests, all passing; no database needed: API/worker/batch/extraction tests patch
  DB calls to the in-memory `tests/fakes.py`; API tests use `ASGITransport` (lifespan skipped) and the
  `client` fixture logs in first.
- `tests/test_converter.py` reads `tests/fixtures/sample.pdf` and asserts extracted content; it
  guards the markitdown → pdfminer/pdfium chain, so assert on content, not exact whitespace.
- New tests that run the lifespan or call `get_db()` do need MongoDB.

## Layout

| Path | Role |
|---|---|
| `app/main.py` | FastAPI app, `/health`, lifespan creates indexes, auth middleware |
| `app/auth.py` | PBKDF2 hashing and HS256 JWT helpers |
| `app/routers/auth.py` | `/auth/login`, `/auth/me`, `/auth/logout` |
| `app/routers/documents.py` | Upload and status endpoints |
| `app/routers/workflow.py` | Read-only `/workflow/logs` and `/workflow/stats` over `workflow_logs` |
| `app/audit.py` | One audit row per authenticated request (noise routes skipped); called from the middleware and login |
| `app/routers/audit.py` | Read-only `/audit/logs` over `audit_logs` (needs `manage_users`) |
| `app/worker.py` | Claims queued docs, converts, extracts and stores the candidate |
| `app/converter.py` | `DocumentConverter` seam, `MarkItDownConverter`, `looks_scanned()` |
| `app/extraction.py` | `CVExtractor` seam, factory, offline parser and LLM fallback wrapper |
| `app/llm_extractor.py` | Ollama/OpenRouter chat client, JSON → `CVProfile` |
| `app/md_backup.py` | Atomic `.md` backup into `extracted_md/` |
| `app/workflow_log.py` | Append-only workflow events and step durations in `workflow_logs` |
| `app/models.py` | `DocumentStatus`, `CVProfile`, response models |
| `app/profiles.py` | `CVProfile` → richer `candidate_profiles` projection |
| `app/db.py`, `app/config.py` | AsyncMongoClient, env config |
| `scripts/seed.py` | Dummy data generator |
| `scripts/process_pdfs.py` | Sequential PDF → `.md` batch workflow |
| `scripts/extract_candidates.py` | Markdown → `candidates` extraction workflow, with `--force` in-place refresh |
| `tests/`, `docs/`, `data/`, `extracted_md/` | Tests, schema docs, local uploads and `.md` backups |
| `..\start.bat` | Dev launcher at the repo root |
| `AGENTS.md` | Constraints and gotchas for coding sessions |

## Troubleshooting

| Symptom | Cause / fix |
|---|---|
| Uploads stay `queued` | Worker is not running |
| Document stuck in `converting` | Wait up to 60s; stale claims are requeued periodically. Check worker logs if it persists |
| `415` on a valid-looking PDF | Bytes must start with `%PDF-` at offset 0 |
| `413` | File exceeds `MAX_UPLOAD_BYTES` (default 10 MiB) |
| `start.bat` reports uv missing | Install uv and put it on PATH |
| Mongo connection errors | Nothing on 27017; run `..\start.bat` or check `MONGO_URL` |

## TODO

Open work, roughly in pipeline order:

- [x] **LLM extraction:** `LLMCVExtractor` asks Ollama/OpenRouter for JSON, validates it into
      `CVProfile`, writes `candidates` with `extraction_model` / `prompt_version`, and falls back to
      the offline parser. Unknown fields stay `None`.
- [x] **`/candidates` endpoint:** paginated list with AND-ed filters (`_filter_query`), server-side
      favorites, RH feedback, reduced profile GET/PUT, soft-archive and hard erase, plus
      `POST /candidates/chat` for the conversational filter assistant.
- [x] **OCR:** `app/ocr.py` (RapidOCR + pypdfium2, `uv sync --extra ocr`) re-reads `needs_ocr`
      documents when `OCR_ENABLED=true`; text still under 200 chars stays `needs_ocr`. Still to do:
      calibrate `looks_scanned()` and OCR accuracy on real scanned CVs.
- [x] **Retry cap:** a stale claim is requeued up to `MAX_ATTEMPTS` (3), then the document becomes
      `failed` with `error="max attempts reached (3)"` instead of looping.
- [ ] **Backoff:** no retry delay/backoff config yet; add one if a network step needs queue-level
      retries (`llm_extractor` already retries transient HTTP statuses in-request).
- [x] **Worker liveness:** stale `converting` docs are requeued at startup and every 60 seconds; no
      manual restart needed.
- [x] **Tests:** the suite covers upload/dedupe/size/status, worker claim/requeue/convert/extract/store,
      the batch PDF→MD workflow, offline extraction and mocked LLM calls/fallback with an in-memory DB.
- [ ] **CI:** run at least `uv run pytest` on push (no workflows exist yet); add lint/typecheck when
      tooling is chosen.
- [x] **Auth:** JWT cookie (`app/auth.py` + middleware) backed by `users`; roles `admin`/`recruiter`/`guest`, guests read-only and masked by `app/masking.py`, hard erase admin-only.
      Create logins with `scripts.create_user.py`.
- [ ] **Project metadata:** replace `description = "Add your description here"` in `pyproject.toml`.

### Skills needed

For the items above:

- **Diagramming / Mermaid** — maintain the `## Project graph` flowchart and the ER diagram in
  `docs/database.md`.
- **Async Python / concurrency** — worker loop, `asyncio.to_thread`, periodic stale-claim sweeps.
- **FastAPI + Pydantic v2** — the candidate API and the `CVProfile` extraction contract.
- **PyMongo async API** — candidate writes and index design; Motor is out.
- **PDF / OCR** — `markitdown` + pdfminer, with a local RapidOCR fallback (`app/ocr.py`) for
  `needs_ocr` documents; keep `looks_scanned()` calibrated on real CVs.
- **LLM integration** — provider SDK (Azure OpenAI / OpenAI / on-prem), structured output into
  `CVProfile`, and prompt-injection hygiene for untrusted CV text.
- **Testing** — pytest-asyncio, httpx `ASGITransport`, plus Mongo-backed integration tests.
- **Tooling / ops** — uv + Python 3.14, Windows `.bat` launchers, CI setup.
