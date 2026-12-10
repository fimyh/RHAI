# RHAI — Agent Instructions

Two projects, two toolchains, no shared build: `backend/` (FastAPI API + worker; uv, Python 3.14) and `frontend/` (Next.js 16, React 19, Tailwind 4, shadcn on **Base UI**, TanStack Table). Run every command from the project directory.

Auth + RBAC + CI are in place: JWT cookie sessions gate every route except `/health`, `/auth/login`, and FastAPI docs. GitHub Actions runs both suites on push/PR.

## Dev Stack — Start Order (manual, no auto-start)

```powershell
# 1. MongoDB (local install, not Docker)
& "F:\MongoDB\mongodb\bin\mongod.exe" --dbpath "F:\MongoDB\data" --bind_ip 127.0.0.1 --port 27017

# 2. Worker (no hot reload — restart after app/ or scripts/ edits)
cd backend && uv run python -m app.worker

# 3. API (uvicorn --reload reloads itself)
cd backend && uv run uvicorn app.main:app --reload

# 4. Frontend
cd frontend && npm run dev
```

- Liveness: `netstat.exe -ano | findstr LISTENING | findstr /R ":27017 :8000 :3000"` + `curl.exe -s http://127.0.0.1:8000/health`
- `uv sync` after pulling; **uv only**, never pip. Quote extras: `uv add "markitdown[pdf]"`
- `start.bat` fails from agent harness (`cmd /k` redirection) — start pieces manually as above
- Mongo is local install; never bind 27017 in compose (would serve different DB)
- Harness restart kills background shells — relaunch all three
- Stop `npm run dev` before `npm run build`; concurrent runs corrupt `.next`

## Auth & RBAC

- JWT in HttpOnly `rhai_session` cookie (or `Authorization: Bearer`). Middleware decodes on every request, compares `ver` claim with `users.token_version`, sets `request.state.user / role / permissions`. Stale/missing = 401.
- Permissions (9): `view`, `view_pii`, `edit`, `upload`, `erase`, `view_archived`, `view_workflow`, `ai_search`, `manage_users`
- Built-in roles: `admin` (all), `recruiter` (view, view_pii, edit, upload, ai_search), `guest` (view only)
- Route guards use `require_permissions("...")` — never role names
- Editing a role's permissions bumps `token_version` for all holders; editing a user (role/password) bumps that user — old sessions die, must re-login
- `AUTH_SECRET` defaults to dev value — set real one in `backend/.env` before leaving localhost
- Create users: `uv run python -m scripts.create_user <username> <password> [--role admin|recruiter|guest|<custom>]` from `backend/`

## Backend Key Endpoints

- `GET /health` — public
- `POST /documents` — requires `upload`; SHA-256 dedupe (202 new, 200 existing); `%PDF-` magic bytes, 10 MiB cap
- `GET /documents` — newest 100 active, no pagination
- `GET /documents/{id}` — returns `converter`, `steps` (per-step status/times)
- `GET /documents/{id}/download` — requires `view_pii`
- `GET /candidates` — AND-filtered, default `page_size=5` max 100; `archived=true` requires `view_archived`
- `POST /candidates/chat` — requires `ai_search`; RAG-style: thread + filters → `{reply, filters, candidates, summary, total}`
- `GET/PUT /candidates/{id}/profile` — reduced shape (no phone/DOB); PUT replaces list fields wholesale
- `PATCH /candidates/{id}/favorite` | `PATCH /candidates/{id}/feedback` (RH notes/rating)
- `POST /candidates/{id}/reextract` — sets `status=queued` + `reextract: true` (409 if already queued/converting)
- `DELETE /candidates/{id}` — soft archive (moves PDF/MD to `archive/`)
- `DELETE /candidates/{id}/erase` — hard delete (all records + files including archive)
- `GET /workflow/logs` (`document_id=`, `limit=`) | `GET /workflow/stats` | `GET /workflow/uploads` (`days=`, default 30)
- `GET /audit/logs` (`username=`, `limit=`, requires `manage_users`)

## Critical Backend Invariants

- **Worker is separate process** — no hot reload. Restart after `app/` or `scripts/` edits.
- **Conversion/extraction never in request handler** — `documents.status` + `claimed_at` = queue. Worker requeues `converting` >10min at startup/every 60s. After 3 attempts → `failed`.
- **markitdown only in `app/converter.py`** behind `DocumentConverter`. Call via `asyncio.to_thread`, never from handler. No OCR.
- **OCR fallback** (`app/ocr.py`, RapidOCR + pypdfium2) runs only on `looks_scanned()` (<200 chars) when `OCR_ENABLED=true`. Replaces `documents.markdown` with `converter="rapidocr"`, then same extractor runs. Still short → `needs_ocr`.
- **One LLM call, one pass** — worker calls `scripts/extract_candidates.process_one` after conversion. Backfill script is only for crashed `converted` docs. `--force` rewrites `done` docs in place.
- **Candidate filters built in one place**: `_filter_query` in `backend/app/routers/candidates.py`. Adding operator there → must teach `backend/tests/fakes.py` (understands `$or`, `$and`, `$all`, `$ne`, `$nin`, `$gt`, `$gte`, `$lt`, `$lte`, `$regex` + `$options`; unknown operator silently matches everything).
- **Searchable fields normalized on write AND read** — country uses `canonical_country` (only mapping). Text criteria use `_rx` (case/accent-insensitive).
- **Archiving is soft, uneven**: `GET /documents` hides archived, `GET /documents/{id}` returns them, `/download` 404s them; candidate routes 404 archived, `?archived=true` lists only archived (requires `view_archived`). No restore endpoint — re-upload returns 200 (dedupe) but stays archived.
- **Dedupe**: `dedupe_key` = sha256(`email:<lower>`) else sha256(`phone:<digits>`); `duplicate_of` = oldest active sharing key. Recomputed on `process_one` and `PUT /profile`. Table shows **Duplicate** badge. Nothing merges/deletes automatically.
- **Extraction pipeline in `scripts/extract_candidates.py` (`process_one`), not `app/`** — editing script changes production extraction.
- **`workflow_logs` append-only** via `app/workflow_log.py` (unique `document_id+pipeline+step+at`). Never log CV text.
- **`audit_logs`** — auth middleware records every authenticated request (method, path, status, IP — no query/body). `POST /auth/login` records success/failure. Skips: `/auth/me`, upload poll, audit read itself.

## Extraction Pipeline

- `CVProfile.quality` (`cv-json-v5`): `score` (0-10), `verdict`, `gaps[]`, `flags[]`. Rides same extraction call. Reaches `candidates` via `model_dump`, not in `candidate_profiles`. Profile GET merges it back. Offline parser leaves `null` → UI shows "Not assessed".
- `usage.total_tokens` → `documents.tokens_used` (0 for offline parser)
- Every extraction cleaned by `clean_profile` (`app/extraction.py`) before storage: drops bullets, badges, level qualifiers, action verbs, fragments; merges split cells. `CVProfile` scalars stay optional (`T | None = None`) — never invent defaults.
- `date_of_birth` and work dates stored as UTC `datetime`; unknown = `None`. Country stored in English (`Maroc` → `Morocco`). `is_current` always boolean.
- Pin `LLM_MODEL` for reproducibility (router models like `openrouter/free` vary per run). Prompt/`LLM_PROMPT_VERSION` change only affects new docs — existing keep old `prompt_version` until `--force` rewrites.
- `backend/.env` overrides every documented default — check it before assuming `LLM_ENABLED` or model.

## Frontend Pages & Quirks

- `components/app-shell.tsx` gates UI: calls `GET /api/auth/me`, redirects to `/login` on 401
- `/dashboard` — KPI cards + pipeline breakdown (`/workflow/stats`) + 30-day upload chart (`/workflow/uploads`)
- `/` — uploads PDFs, polls `GET /api/documents/{id}` until `isTerminal`; without `upload` permission shows "Upload not allowed"
- Workflow card uses shadcn Queue pattern (`Trace`/`TraceCollapsible`) — stages from real backend `steps` (OCR item appears only when OCR ran)
- `STATUS_HINTS`, `STATUS_TOASTS`, `WORKFLOW_STAGES` in `app/page.tsx` are `Record<DocumentStatus, …>` — new backend status breaks build until all three updated
- `/candidates`, `/candidates/favorites`, `/candidates/archived` reuse `CandidatesTable` (archived read-only; `/archived` requires `view_archived`)
- `/candidates/filters` — tabbed form, each tab badged with filled count; "N matching" badge rides table's `onTotal` callback (no second request)
- `/candidates/{documentId}` — profile, saves notes/rating via `PATCH /feedback`, queues `POST /reextract` behind confirm
- `/workflow` requires `view_workflow` (admin default) — renders `workflow_logs` via `/workflow/stats` + `/workflow/logs`
- `/ai-chat` requires `ai_search` (admin+recruiter default) — RAG-style: prompt → LLM generates filters → backend searches → LLM summarizes → `{reply, filters, candidates, summary, total}`
- `/users` requires `manage_users` — Users tab + Roles & permissions tab (built-ins protected, `admin` cannot lose `manage_users`)
- `/audit` requires `manage_users` — newest `audit_logs` with username filter
- `components/app-sidebar.tsx` filters links by `session.permissions`
- `favorite` on `candidates`, never localStorage. `candidate_profiles` holds no RH feedback.
- Emails blurred in table/details when session lacks `view_pii` (server-side masking separate)
- Candidate completeness computed in browser, never stored: `listCompleteness`/`profileCompleteness` in `lib/candidates.ts` (5 fields: name, email, location, ≥1 skill, ≥1 role with company/title)
- Quality column = `n/5` (RH fields) + `AI n/10` (from `quality_score`). Extraction column = icon only (document vs scan for `rapidocr`)

## Frontend Stack Quirks (Next 16 + Base UI)

- `components.json` uses `base-nova` style on **Base UI, not Radix**: composition = `render={<Link href="…" />}`, not `asChild`; `Button` as non-button needs `nativeButton={false}`; link as button = `<a className={buttonVariants(…)}>`
- Icons = `lucide-react`; `cn` = npm package `cn` (`lib/utils.ts` re-exports); new primitives = `npx shadcn add <name>`
- Base UI `Tabs` unmounts inactive panels — keep form state in React state (as `CandidateSearch` does with `draft`)
- `app/**/page.tsx` = thin wrappers; fetching/state in `use client` components under `components/**` with `cache: "no-store"`
- `next.config.ts` rewrites `/api/*` → `http://127.0.0.1:8000` (override with `BACKEND_URL`); `allowedDevOrigins: ["127.0.0.1"]` — backend needs no CORS
- **Next 16 differs from training data** — read `frontend/node_modules/next/dist/docs/` before writing frontend code
- `frontend/AGENTS.md` auto-regenerated by `next dev` — commit with your work

## Internationalization (i18n)

- English (`en`) and French (`fr`) via `frontend/lib/i18n.tsx`
- `LanguageProvider` wraps app in `app-shell.tsx`; persists in `localStorage` (`rhai:locale`)
- Use `useLanguage()` hook: `{ locale, setLocale, t }` where `t(key)` looks up translations
- Add keys to both `en` and `fr` objects in `i18n.tsx`; keep in sync
- Settings page (`/settings`) has language `Select` (EN/FR); changes apply immediately

## Contracts Duplicated Across Projects

- Status/API shapes: `backend/app/models.py` ↔ `frontend/lib/documents.ts` (`TERMINAL`, `DocumentStep`, `DocumentResponse.converter`/`steps`) and `frontend/lib/candidates.ts` (`CandidateListItem`, `CandidateProfile`, `CandidateFilters`)
- Workflow shapes: `frontend/lib/workflow.ts` ↔ `app/routers/workflow.py`
- Auth shapes: `frontend/lib/users.ts` (`PERMISSIONS`, `Role`, `User`) ↔ `app/rbac.py` + `app/routers/{users,roles}.py`; `Session.permissions` from `GET /auth/me`
- **Update both sides when status/response field changes**
- One extraction, one LLM call, two collections: worker writes `candidates` (served by `/candidates`) and `candidate_profiles` (`app/profiles.py`) from same `CVProfile` — never add second LLM call

## Git, Privacy, Docs

- `.gitattributes` = `* -text` (byte-for-byte). Never enable line-ending normalization — rewrites `tests/fixtures/sample.pdf` and corrupts it
- Gitignored (never commit): `backend/.env`, `backend/data/`, `backend/extracted_md/`, `backend/archive/`, `backend/worker-debug.log`, `backend/or.txt`
- `app/config.py` loads `.env` with `setdefault` — shell values win; copy `.env.example` (defaults: `mongodb://localhost:27017`, db `rhai`, `data/uploads`, 10 MiB, `LLM_ENABLED=false`, `LLM_PROVIDER=ollama`, `LLM_MODEL=llama3.1`, `AUTH_SECRET=dev-insecure-…`, `AUTH_TOKEN_TTL_MINUTES=480`, `RETENTION_DAYS=730`, `OCR_ENABLED=false`)
- Mongo scripts (from `backend/`): `uv run python -m scripts.seed` (100 dummy docs), `scripts.process_pdfs`, `scripts.extract_candidates`, `scripts.check_extraction` (read-only quality gate, exits 1 on shell), `scripts.create_user`, `scripts.clean_all --yes` (irreversible: wipes all 5 collections + every PDF/MD copy)
- Docs move with code: update `README.md` (incl. "Interventions by date"), `backend/README.md`, `backend/docs/database.md`, and tests when endpoints/statuses/collections change. Deeper backend invariants in `backend/AGENTS.md`
- `RHAI_EVOL.md` = aspirational roadmap — **not implemented**. Do not build from it unless asked; JWT auth + admin-managed roles + local OCR fallback are the shipped items

## Verification

- No lint, formatter, separate typecheck, pre-commit, or `opencode.json`
- Backend: `uv run pytest` (needs no Mongo — `ASGITransport` skips lifespan, DB patched to `tests/fakes.py`; patch `app.main.get_db` and log in against `seeded_db`; run from `backend/`; `pyproject.toml` sets `asyncio_mode = "auto"` and `pythonpath = ["."]` — no `@pytest.mark.asyncio`)
  - One test: `uv run pytest tests/test_api.py::test_health`
  - Tests running lifespan or calling `get_db()` need live Mongo
  - `tests/test_converter.py` asserts PDF content, not exact whitespace
- Frontend: `npm run build` + `npm test` (`node --experimental-strip-types --test` runs `lib/documents.test.ts` + `lib/candidates.test.ts`; no runner config — new test file must be added to script)
  - One test: `node --experimental-strip-types --test lib/candidates.test.ts`
  - `npm run build` is the typecheck

## Key Files to Know

| Area | Files |
|------|-------|
| API entry | `backend/app/main.py` |
| Worker entry | `backend/app/worker.py` |
| Auth | `backend/app/auth.py`, `backend/app/rbac.py` |
| Conversion | `backend/app/converter.py` |
| OCR | `backend/app/ocr.py` |
| Extraction | `backend/scripts/extract_candidates.py` (`process_one`) |
| Candidate filters | `backend/app/routers/candidates.py` (`_filter_query`) |
| Test fakes | `backend/tests/fakes.py` |
| Frontend shell | `frontend/components/app-shell.tsx` |
| Upload page | `frontend/app/page.tsx` |
| Candidates table | `frontend/components/candidates-table.tsx` |
| Search | `frontend/components/candidate-search.tsx` |
| Types (duplicated) | `backend/app/models.py` ↔ `frontend/lib/documents.ts` / `candidates.ts` / `workflow.ts` |
| i18n | `frontend/lib/i18n.tsx` |