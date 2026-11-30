# RHAI

Local CV-ingestion app: a FastAPI backend uploads PDFs, a separate worker converts them to markdown
and extracts structured candidate profiles into MongoDB, and a Next.js frontend displays the results.

Two independent toolchains in one repo:

| Directory | Stack | Runs on |
|---|---|---|
| `backend/` | Python 3.14, uv, FastAPI, PyMongo, markitdown, pytest | API `:8000`, worker (separate process) |
| `frontend/` | Next.js 16, React 19, Tailwind 4, shadcn/ui, node:test | Dev server `:3000` |

There is no authentication and no CI yet. Do not expose the API beyond localhost.

## Quick start (Windows)

Prerequisites: Python 3.14 with `uv` on PATH, Node.js with `npm`, and a local MongoDB install
(listening on `127.0.0.1:27017`, or let the launcher start one).

```powershell
.\start.bat   # from the repo root
```

That single script starts MongoDB if the port is closed, the worker, the API and the frontend. It
also runs `npm install` when `frontend/node_modules` is missing. Close the worker/API/frontend
windows to stop. MongoDB paths are configured at the top of `start.bat` — edit them for another
machine. Do not add a compose file binding `27017`: it would silently use a different database.

- Frontend: `http://localhost:3000`
- API: `http://127.0.0.1:8000`; docs `/docs`, `/redoc`, `/openapi.json`

Backend and frontend can also be started separately:

```powershell
# backend/ — two terminals
uv run python -m app.worker
uv run uvicorn app.main:app --reload

# frontend/
npm install
npm run dev
```

The worker must be running: without it uploads stay `queued`. The worker has **no hot reload** —
restart it after changing `backend/app/` or `backend/scripts/`; the API reloads itself.
The frontend proxies `/api/*` to `http://127.0.0.1:8000` via `next.config.ts`, so no CORS setup is
needed. Override the target with `BACKEND_URL` before `npm run dev` or `npm run build`.

## How it works

```text
POST /documents  → 202 + status=queued, raw PDF saved (SHA-256 dedupe)
    ↓ worker claim (attempts += 1, claimed_at)
converting       → markitdown in a worker thread → markdown on the document
    ↓ atomic backup → extracted_md/<sha256>.md
converted ─ or ─ needs_ocr (under 200 chars of text; no OCR implemented)
    ↓ same worker pass: JSON → CVProfile → candidate + candidate_profile
extracting → done        | failure → failed (error stored)
```

Only `needs_ocr`, `done` and `failed` are terminal; `converted` is a brief hand-off state. The worker
requeues `converting` documents older than 10 minutes at startup and every 60 seconds. Both the raw
PDF and the markdown are kept, so re-extraction never re-converts.

Extraction is LLM-first when `LLM_ENABLED=true` and falls back to an offline parser on any LLM
error. `candidates.extraction_model` records which one ran. Unknown fields stay `None` — values are
never invented. Every result is cleaned of CV-layout noise (bullets, badges, split table fragments)
before storage. Both collections come from that single extraction; there is no second LLM call.
The offline parser handles French/English header fields but cannot read multi-column table CVs,
which need the LLM path.

## HTTP API

| Method | Path | Result |
|---|---|---|
| `GET` | `/health` | `{"status":"ok"}` |
| `POST` | `/documents` | `202` with `{id, status, ...}` when queued, `200` when the same SHA-256 is already stored; `413` above the size cap, `415` if bytes do not start with `%PDF-` |
| `GET` | `/documents` | Newest 100 active documents (id, filename, status, `tokens_used`) |
| `GET` | `/documents/{id}` | Status, metadata and `tokens_used`; `404` for an invalid or unknown id |
| `GET` | `/documents/{id}/download` | Streams the stored PDF as an attachment; `404` if the file is missing |
| `GET` | `/candidates` | Paginated candidate list where every criterion ANDs: `q,name,email,phone,skills,company,role,school,degree,language,certification,city,country,summary,source_language,extraction_model,judgment,notes,min_rating,max_rating,min_quality,max_quality,imported_from,imported_to,favorite,archived,page,page_size` (`skills` repeats for must-have-all; `archived=true` lists soft-removed records only) |
| `GET` | `/candidates/{document_id}/profile` | Reduced profile: no phone number or date of birth; includes RH notes/rating and the AI quality assessment |
| `PUT` | `/candidates/{document_id}/profile` | Edit the reduced profile; updates `candidates` and `candidate_profiles` in place |
| `PATCH` | `/candidates/{document_id}/favorite` | Persist `favorite` on `candidates` |
| `PATCH` | `/candidates/{document_id}/feedback` | Store RH notes and a 0–10 rating on `candidates` |
| `DELETE` | `/candidates/{document_id}` | Soft remove: archive records and move PDF/markdown files to `archive/` |

Frontend pages: `/` uploads a PDF and polls document status (with token usage), then resets the
workflow chain once every step passes; `/documents` lists
newest active documents with status badges and a PDF download action; `/candidates`,
`/candidates/favorites` and `/candidates/archived` share the candidate table (archived rows are
read-only) with a **Quality** column: `n/5` for the fields RH needs (name, email, location, skills,
work experience — computed in `frontend/lib/candidates.ts`, never stored) and `AI n/10` for the model's
read of the document; `/candidates/filters` is the search engine — one form with every criterion the
list endpoint accepts, driving the same table; `/candidates/{documentId}` shows the profile and saves RH notes/rating. Row actions on
active candidates edit the profile in a sheet or soft-archive it after confirmation.
`/workflow` and `/ai-chat` are stubs; `/settings` is a localStorage dark-mode toggle.

Upload validation uses `%PDF-` magic bytes, not filename or content-type. Re-uploading the same PDF
returns the existing document. In PowerShell use `curl.exe`; bare `curl` is `Invoke-WebRequest`.

```powershell
curl.exe -F "file=@tests/fixtures/sample.pdf" http://127.0.0.1:8000/documents
curl.exe http://127.0.0.1:8000/candidates?page=1
```

## Configuration

Copy `backend/.env.example` to `backend/.env`. `app/config.py` loads it at startup with shell
variables taking precedence. Defaults:

| Variable | Default | Purpose |
|---|---|---|
| `MONGO_URL` | `mongodb://localhost:27017` | PyMongo connection string |
| `MONGO_DB` | `rhai` | Database name |
| `UPLOAD_DIR` | `data/uploads` | Local PDF storage |
| `MAX_UPLOAD_BYTES` | `10485760` (10 MiB) | Upload limit |
| `MD_BACKUP_DIR` | `extracted_md` | Markdown backup dir, relative to `backend/` |
| `ARCHIVE_DIR` | `archive` | Where soft-removed PDFs/markdown go, relative to `backend/` |
| `LLM_ENABLED` | `false` | `true` enables the LLM extractor |
| `LLM_PROVIDER` | `ollama` | `ollama` or `openrouter` |
| `LLM_MODEL` | `llama3.1` | Provider model name |
| `OLLAMA_URL` | `http://localhost:11434` | Ollama base URL |
| `OPENROUTER_URL` | `https://openrouter.ai/api/v1` | OpenRouter base URL |
| `OPENROUTER_API_KEY` | empty | Provider key — secret, see below |
| `LLM_TIMEOUT_SECONDS` / `LLM_MAX_TOKENS` / `LLM_TEMPERATURE` | `60` / `4096` / `0` | LLM call settings |
| `LLM_PROMPT_VERSION` | `cv-json-v5` | Stored with each candidate; bump after prompt changes — `backend/.env` overrides the code default |
| `BACKEND_URL` (frontend) | `http://127.0.0.1:8000` | Rewrite target in `next.config.ts` |

`LLM_PROVIDER` must match `LLM_MODEL` (`openrouter/...` for OpenRouter). OpenRouter requests send
`reasoning: {"effort":"none"}`: without it some models spend the token budget thinking and return an
empty body, which silently triggers the offline parser. Router models such as `openrouter/free`
produce different results on each run — pin a specific model when output must be reproducible.

## Commands

From `backend/`:

| Command | What it does |
|---|---|
| `uv sync` | Sync the locked environment after pulling; uv only, never pip or requirements.txt |
| `uv add "markitdown[pdf]"` | Add a dependency; quote extras |
| `uv run uvicorn app.main:app --reload` | API only |
| `uv run python -m app.worker` | Worker: convert → extract → store |
| `uv run pytest` | Full suite; no Mongo needed |
| `uv run pytest tests/test_api.py::test_health` | One test |
| `uv run pytest tests/test_converter.py` | One file (assert on content, not exact whitespace) |
| `uv run python -m scripts.seed` | 100 dummy candidates/documents; idempotent, needs Mongo |
| `uv run python -m scripts.process_pdfs` | One batch pass over `data/uploads`; `--interval SECONDS` repeats |
| `uv run python -m scripts.extract_candidates` | Backfill leftover `converted` docs; `--interval SECONDS` repeats |
| `uv run python -m scripts.extract_candidates --force` | Refresh every `done` doc's candidate and profile in place |

`--force` uses `$set`, preserving `_id`, `document_id` and `created_at`. The backfill script is only
for documents left in `converted` by a crash; normal extraction happens in the worker's own pass.

From `frontend/`: `npm install`, `npm run dev`, `npm run build`, `npm test`. There is no separate
lint or typecheck script. `npm run build` is the production verification step. Stop `npm run dev`
before building: both write `.next`, and concurrent runs corrupt Turbopack's cache until `.next` is
deleted and dev is restarted.

## Data

MongoDB database `rhai`, four collections:

| Collection | Contents |
|---|---|
| `documents` | Unique `sha256`, status/`claimed_at` queue, raw PDF, markdown, backup refs, `steps`, `attempts`, `error` |
| `candidates` | One per document: contact, skills, experiences, education, languages, extraction metadata |
| `candidate_profiles` | One per document: richer nested `contact` / `work_experience` / `metadata`, BSON dates |
| `workflow_logs` | Append-only step events with `pipeline`, `at`, `duration_ms`, optional error/path/reason |

Unique indexes cover `documents.sha256`, `candidates.document_id`, `candidate_profiles.document_id`
and `workflow_logs.{document_id, pipeline, step, at}`; search indexes cover email, skills and company.
Full schema: `backend/docs/database.md`. Never log CV text (PII) to the workflow log.

## Conventions and gotchas

- uv only in `backend/`; Python 3.14. Use `AsyncMongoClient`, never Motor (deprecated).
- `markitdown` is imported only in `backend/app/converter.py`, behind `DocumentConverter`; call the
  sync conversion via `asyncio.to_thread`, never from a request handler. It does not OCR.
- `CVProfile` scalars stay optional; do not invent defaults. Capture every CV section present.
- Status and API shapes are duplicated: `backend/app/models.py` ↔ `frontend/lib/documents.ts`
  (`TERMINAL`) and `frontend/lib/candidates.ts` (`CandidateListItem`, `CandidateProfile`). Update both
  sides when statuses or response fields change.
- Next 16 breaks older conventions: read the matching guide in
  `frontend/node_modules/next/dist/docs/` before writing frontend code. The `frontend/AGENTS.md`
  block is auto-regenerated by `next dev`.
- Tests patch DB calls to `tests/fakes.py` and use `ASGITransport` (lifespan skipped). Tests that run
  the lifespan or call `get_db()` need a live MongoDB.
- `backend/AGENTS.md` holds deeper backend invariants; `backend/README.md` holds implementation detail.

## Secrets and privacy

- API keys belong **only** in `backend/.env` (gitignored) or in shell variables. Never commit them,
  paste them into docs, or log them. `.env.example` contains names and defaults, no real values.
- No real CV data, candidate names, phone numbers or dates of birth belong in tests, fixtures or docs.
  Tests use dummy data; the profile endpoint deliberately omits phone and date of birth.
- There is no auth yet — keep the stack on localhost until authentication is added.

## Troubleshooting

| Symptom | Cause / fix |
|---|---|
| Uploads stay `queued` | Worker is not running |
| Stuck in `converting` | Wait up to 60s; stale claims are requeued periodically |
| `415` on a valid PDF | Bytes must start with `%PDF-` at offset 0 |
| `413` | File exceeds `MAX_UPLOAD_BYTES` |
| Empty extraction results | LLM disabled/failed on a table CV; enable `LLM_ENABLED` with a pinned model |
| Mongo connection errors | Nothing on `27017`; run `start.bat` or check `MONGO_URL` |
| Worker edits not taking effect | Restart the worker window (no hot reload) |
| `/` returns `Internal Server Error` | Delete `frontend/.next`, stop duplicate dev servers and restart one `npm run dev`; never run `npm run build` while dev is live |

## Interventions by date

Dates come from git history; the 2026-11-30 entry is the current uncommitted worktree (not a commit).

### 2026-11-30

- Frontend: `/documents` table with status badges, token counts and a PDF download action; `/candidates/archived` read-only page and sidebar link; sidebar sub-link icons. Row actions now edit a candidate via `PUT /profile` in a sheet and soft-archive it via `DELETE` after confirmation. The details page saves RH notes/rating through `PATCH /feedback` (16-character judgment counter, 0–10 rating). Token usage appears on the upload card and workflow trailing line.
- Fixed `/` returning 500: removed the corrupted `frontend/.next` Turbopack cache and restarted a single dev server; documented the dev/build conflict in `AGENTS.md`.
- Upload page: `POST /documents` now answers `200` (not `202`) when the SHA-256 is already stored, and the page shows an "Already uploaded" warning toast instead of the status toast. Once every workflow step passes (`done`), the chain, the document card and the saved document id reset to idle ~2s after the success toast.
- Candidate quality: `frontend/lib/candidates.ts` scores each extraction against the five fields RH needs (name, email, location, ≥1 skill, ≥1 role) — shown in a dedicated **Quality** column of `CandidatesTable` alongside the AI score, and repeated in the details header. Derived on read, never persisted, so `PUT /profile` edits re-score immediately. Covered by the new `lib/candidates.test.ts` (`npm test` now runs both test files).
- AI quality assessment: `CVProfile.quality` (`QualityAssessment` — `score` clamped 0-10, `verdict`, `gaps[]`, `flags[]`) rides the **same** extraction call, so the one-LLM-call rule holds. Prompt bumped to `cv-json-v5` (also in `backend/.env`, which overrides the code default). Stored on `candidates` only, returned by `GET /candidates/{document_id}/profile` and as `quality_score` by `GET /candidates`; shown in the table's **Quality** column as `AI n/10` and on `/candidates/{documentId}` as a badge plus an "AI quality assessment" block. Candidates extracted offline or under `cv-json-v4` read "Not assessed"; re-grade them with `uv run python -m scripts.extract_candidates --force` while `LLM_ENABLED=true`.
- Search page `/candidates/filters` (sidebar sub-link "Filters"): `CandidateSearch` exposes every list criterion — name, email, phone, skills (must-have-all), role, company, school, degree, certification, language, city, country, summary, CV language, extraction model, RH judgment, felt experience, min/max RH rating, min/max AI score, imported from/to — all AND-ed by the new `_filter_query` in `app/routers/candidates.py`, and laid out as six shadcn **tabs** (`components/ui/tabs.tsx`, Base UI, added with `npx shadcn add tabs` — no new dependency) each badged with its filled count. Results reuse `CandidatesTable` through a new `filters` prop, and `lib/documents.ts` gained `candidateSearchParams` (covered by a new `npm test` case). `tests/fakes.py` learned `$and`, `$all`, `$gt` and `$lte`.
- Verification: `uv run pytest -q` → 75 passed; `npm run build` and `npm test` pass; live download returns `application/pdf` with an attachment header.

### 2026-11-29

- Backend: server-side favorites (`favorite` on `candidates` and the `?favorite=` filter), RH feedback (`felt_experience`, `rh_judgment`, `rh_rating`), reduced-profile `PUT`, and soft-archive `DELETE` (`ARCHIVE_DIR`; records kept, PDF/markdown files moved to `archive/`). Archived records are skipped by list, profile, worker and backfill.
- Backend: LLM `usage.total_tokens` is stored on `documents.tokens_used` and returned by `GET /documents/{id}` (0 for the offline parser).
- Frontend: favorites moved from localStorage to `PATCH /favorite`, with a `/candidates/favorites` sidebar subpage; new `/candidates/{documentId}` details page with the RH notes/rating dialog and links from the table/Sheet. `Edit profile`/`Delete profile` were still disabled UI placeholders at this point (implemented on 2026-11-30).
- Upload page restores the last document id from localStorage and displays token usage. Tests, docs and `AGENTS.md` were updated alongside the API changes, including this log.

### 2026-11-28

- `b56584b` Initial comment (full app scaffold): FastAPI upload/worker/extraction stack, MongoDB collections/scripts/tests, Next.js upload and candidate UI, root launcher and docs.
- `f1a6efe` Dark mode: settings toggle persisted in localStorage and applied to the document theme.
