# RHAI

Two projects with separate toolchains: `backend/` (FastAPI API + separate conversion/extraction worker; uv, Python 3.14) and `frontend/` (Next.js 16/Tailwind 4/shadcn). Run commands from the project directory.

Read `backend/AGENTS.md` before backend changes and `frontend/AGENTS.md` before frontend code — the latter warns that Next 16 breaks older conventions; read the matching guide in `frontend/node_modules/next/dist/docs/`. `README.md` is a good overview, but its HTTP table is incomplete; routers/pages are authoritative. No CI or auth yet — keep the stack on localhost.

## Current wiring

- API (`backend/app/main.py` + routers): `GET /health`, `POST /documents`, `GET /documents/{id}`, `GET /candidates?q=&favorite=&page=&page_size=`, `GET`/`PUT /candidates/{document_id}/profile` (reduced profile: no phone or DOB), `PATCH /candidates/{document_id}/favorite`, `PATCH /candidates/{document_id}/feedback` (RH notes/rating on `candidates`), `DELETE /candidates/{document_id}` (soft remove to `archive/`).
- `/` uploads via `POST /api/documents` and polls `GET /api/documents/{id}` until `isTerminal`; the last document id is kept in localStorage.
- `/candidates` and `/candidates/favorites` reuse `CandidatesTable` (`favorite=true` on favorites); favorite is persisted in `candidates`, not localStorage. Row actions open the profile `Sheet` and link to `/candidates/{documentId}`.
- `/candidates/{documentId}` renders the reduced profile in blocks and saves RH notes/rating via `PATCH /feedback`; UI `Edit profile`/`Delete profile` stay disabled despite backend `PUT`/`DELETE`.
- `/workflow` and `/ai-chat` are `ComingSoon` stubs; `/settings` is a localStorage dark-mode toggle.

## Commands

- Root `start.bat` is the single dev launcher: mongod (if needed) + worker + API (:8000) + `npm run dev` (:3000); it runs `npm install` if `frontend/node_modules` is missing.

Backend (from `backend/`):

- `uv sync` after pulling; uv only, never pip/requirements.txt. `uv add "<pkg>"` — quote extras (`uv add "markitdown[pdf]"`).
- Manual backend (without `start.bat`, from `backend/`): `uv run python -m app.worker` and `uv run uvicorn app.main:app --reload` in separate terminals. Without the worker, uploads stay `queued`. The worker has no hot reload — restart it after `app/` or `scripts/` edits; the API reloads itself.
- `uv run pytest` needs no Mongo (ASGITransport skips lifespan; DB calls patched to `tests/fakes.py`); one test: `uv run pytest tests/test_api.py::test_health`. Tests that run the lifespan or call `get_db()` need Mongo.
- Mongo-backed scripts: `uv run python -m scripts.seed` (idempotent), `uv run python -m scripts.process_pdfs`, `uv run python -m scripts.extract_candidates`; both latter scripts accept `--interval SECONDS`, but only `extract_candidates --force` refreshes every `done` doc's `candidates` + `candidate_profiles` in place.

Frontend (from `frontend/`):

- `npm install`, `npm run dev` (:3000), `npm run build` (no separate lint/typecheck script), `npm test` (one `node:test` file using `node --experimental-strip-types`).
- `/api/*` is rewritten to `http://127.0.0.1:8000` by `next.config.ts`; set `BACKEND_URL` before `dev`/`build` to override. No backend CORS change is needed.
- In PowerShell use `curl.exe`; bare `curl` is `Invoke-WebRequest`.

## Environment / cross-project contracts

- Mongo is the local install `F:\MongoDB\mongodb\bin\mongod.exe` with data at `F:\MongoDB\data`, not Docker. Do not bind 27017 in a compose file — it would serve a different database.
- `backend/.env` is loaded by `app/config.py` with `setdefault`, so shell values win; copy `.env.example`. Defaults: `MONGO_URL=mongodb://localhost:27017`, `MONGO_DB=rhai`, `UPLOAD_DIR=data/uploads`, 10 MiB cap, `LLM_ENABLED=false`.
- Status and API shapes are duplicated across projects: `backend/app/models.py` ↔ `frontend/lib/documents.ts` (`TERMINAL`) and `frontend/lib/candidates.ts` (`CandidateListItem`, `CandidateProfile`, now with optional `favorite`); `DocumentResponse` also carries `tokens_used` (LLM total tokens, 0 offline). The worker finishes `converted` docs in the same pass, so only `needs_ocr`, `done`, `failed` are terminal — update both sides if statuses or response fields change.
- The worker writes two collections per document: legacy `candidates` (what `/candidates` serves) and richer `candidate_profiles` (`backend/app/profiles.py`, nested `contact`/`work_experience`/`metadata`, BSON dates). Both come from the same `CVProfile` — one LLM call, never a second agent — and both are cleaned of CV-layout noise (bullets, badges, split fragments) before being written. `scripts/extract_candidates.py --force` refreshes every `done` document in place.
- Deeper backend invariants/schema: `backend/AGENTS.md`, `backend/README.md`, `backend/docs/database.md`. `tests/test_converter.py` asserts PDF content, not exact whitespace.
