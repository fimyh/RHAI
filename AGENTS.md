# RHAI

Two projects, two toolchains, no shared build: `backend/` (FastAPI API + a separate conversion/extraction worker; uv, Python 3.14) and `frontend/` (Next.js 16, React 19, Tailwind 4, shadcn on **Base UI**). Run every command from the project directory.

Entrypoints: `backend/app/main.py` (API; the lifespan creates indexes), `backend/app/worker.py` (queue loop, own process), `frontend/app/` (App Router pages). No auth, no CI — keep the stack on localhost.

## Dev stack

Nothing auto-starts. Root `start.bat` is the human launcher (mongod if needed → worker → API :8000 → `npm run dev` :3000, and `npm install` when `frontend/node_modules` is missing) but it **fails from the agent harness**: its `cmd /k` windows trigger "la redirection de l'entrée n'est pas prise en charge". Start the pieces yourself, in this order:

```powershell
& "F:\MongoDB\mongodb\bin\mongod.exe" --dbpath "F:\MongoDB\data" --bind_ip 127.0.0.1 --port 27017
uv run python -m app.worker            # from backend/ — no hot reload
uv run uvicorn app.main:app --reload   # from backend/
npm run dev                            # from frontend/
```

- Liveness check: `netstat.exe -ano | findstr LISTENING | findstr /R ":27017 :8000 :3000"` and `curl.exe -s http://127.0.0.1:8000/health`. In PowerShell, bare `curl` is `Invoke-WebRequest` — always `curl.exe`.
- Mongo is that local install, not Docker. Never bind 27017 in a compose file: it would silently serve a different database.
- Without the worker, uploads stay `queued`. Restart it after `app/` or `scripts/` edits (`uvicorn --reload` reloads itself). A harness restart kills these background shells and the ports go quiet — relaunch them.
- `uv sync` after pulling; **uv only**, never pip or `requirements.txt`. Quote extras: `uv add "markitdown[pdf]"`.

## Verify

- There is no lint, formatter, typecheck, CI, pre-commit or `opencode.json` config in this repo — do not hunt for one. Verification is `uv run pytest` for the backend and `npm run build` + `npm test` for the frontend.
- `uv run pytest` needs no Mongo: `ASGITransport` skips the lifespan and DB calls are patched to `tests/fakes.py`. One test: `uv run pytest tests/test_api.py::test_health`. `pyproject.toml` sets `asyncio_mode = "auto"` and `pythonpath = ["."]`, so run from `backend/` and do not add `@pytest.mark.asyncio`. Tests that run the lifespan or call `get_db()` need a live Mongo. `tests/test_converter.py` asserts PDF content, not exact whitespace.
- `npm test` runs `lib/documents.test.ts` and `lib/candidates.test.ts` (`node --experimental-strip-types --test`); there is no runner config, so a new test file must be added to that script. `npm run build` is the typecheck.
- Stop `npm run dev` before `npm run build` and keep exactly one dev server: both write `frontend/.next`, and concurrent runs corrupt the Turbopack cache until `.next` is deleted and dev restarted.

## API and page wiring

- Endpoints: `GET /health`; `POST /documents` (SHA-256 dedupe — `202` when newly queued, `200` when the PDF already exists; `%PDF-` magic bytes, 10 MiB cap); `GET /documents` (newest 100 active); `GET /documents/{id}`; `GET /documents/{id}/download`; `GET /candidates` with every criterion AND-ed — `q,name,email,phone,skills(repeatable = must have all),company,role,school,degree,language,certification,city,country,summary,source_language,extraction_model,judgment,notes,min_rating,max_rating,min_quality,max_quality,imported_from,imported_to,favorite,archived,page,page_size` (`archived=true` lists soft-removed records only); `GET`/`PUT /candidates/{document_id}/profile` (reduced: no phone, no DOB); `PATCH /candidates/{document_id}/favorite`; `PATCH /candidates/{document_id}/feedback`; `DELETE /candidates/{document_id}` (soft remove to `archive/`).
- The candidate filters are built in one place, `_filter_query` in `backend/app/routers/candidates.py`. When you add an operator there, teach `backend/tests/fakes.py` too — it only understands `$or`, `$and`, `$all`, `$ne`, `$nin`, `$gt`, `$gte`, `$lt`, `$lte` and `$regex`, and a missing one makes tests fail with `0 == 1` instead of a real error.
- Archiving is deliberately uneven: `GET /documents` hides archived docs, `GET /documents/{id}` still returns them, `/download` 404s them. Every candidate route 404s archived records, and `?archived=true` lists only archived ones. The worker claim and `extract_candidates` skip archived docs; `process_pdfs` needs no filter because archiving moves the PDF out of `data/uploads`. There is no restore endpoint.
- Pages: `/` uploads and polls `GET /api/documents/{id}` until `isTerminal` (last id in localStorage; a run that ends in `done` clears the chain, the document card and the saved id ~2s after the success toast, so a reload never replays a finished run). A duplicate upload answers `200` and shows an "Already uploaded" toast instead of the status toast. `/documents` is a table with a PDF download action; `/candidates`, `/candidates/favorites` and `/candidates/archived` reuse `CandidatesTable` (archived rows read-only); `/candidates/filters` is the search engine — `CandidateSearch` holds every criterion in a tabbed form (six groups, each tab badged with how many of its fields you filled; the draft lives in React state so switching tabs never loses a value), passes `filters` down to the same `CandidatesTable`, and shows "N matching" + "N filters applied" badges in its title — the count rides the `onTotal` callback already added to `CandidatesTable`, so it never costs a second request; `CandidatesTable` keeps its own quick-text box which ANDs with them. `/candidates/{documentId}` renders the profile and saves notes/rating via `PATCH /feedback`. Row actions open the profile `Sheet`, edit via `PUT /profile` — send the **full** GET shape, PUT replaces list fields wholesale — or soft-archive via `DELETE` after a confirm dialog. `/workflow` and `/ai-chat` are `ComingSoon` stubs; `/settings` is a localStorage dark-mode toggle.
- `favorite` lives on `candidates`, never localStorage. `candidate_profiles` holds no RH feedback.
- Candidate completeness ("does the CV have what RH needs") is computed in the browser and never stored: `listCompleteness` / `profileCompleteness` in `frontend/lib/candidates.ts` check five fields (name, email, location, ≥1 skill, ≥1 role with company/title) from data both candidate endpoints already return. The `CandidatesTable` has a dedicated **Quality** column (`n/5` + `AI n/10`), and the details header repeats both badges. Do not persist the completeness score — `PUT /profile` edits would stale it, and education/languages are excluded on purpose.
- The AI quality read (`cv-json-v5`) rides the **same** extraction call: `QualityAssessment` (`score` 0-10 clamped, `verdict`, `gaps[]`, `flags[]`) is a field of `CVProfile`, so it lands on `candidates` via `model_dump`, is absent from `candidate_profiles`, and the profile GET returns it from `candidates`. `GET /candidates` items expose `quality_score` only — the verdict, gaps and flags stay on the profile endpoint so list payloads stay small. It grades the document, never the person. Offline extraction (`LLM_ENABLED=false`) leaves it `None` — that is why the details page shows "Not assessed" instead of a number.

## Contracts duplicated across projects

- Status/API shapes exist twice: `backend/app/models.py` ↔ `frontend/lib/documents.ts` (`TERMINAL`) and `frontend/lib/candidates.ts` (`CandidateListItem`, `CandidateProfile`). The worker finishes `converted` docs in the same pass, so only `needs_ocr`, `done` and `failed` are terminal. Update both sides when a status or response field changes.
- One extraction, one LLM call, two collections: the worker writes legacy `candidates` (what `/candidates` serves) and richer `candidate_profiles` (`backend/app/profiles.py`, nested `contact`/`work_experience`/`metadata`, BSON dates) from the same `CVProfile`, cleaned of CV-layout noise. Never add a second agent call.
- Pin `LLM_MODEL` for reproducible output: router models such as `openrouter/free` return different extractions per run. `DocumentResponse.tokens_used` is the LLM total (0 offline).

## Frontend quirks (Next 16 + Base UI)

- `components.json` uses the `base-nova` style on **Base UI, not Radix**: composition is `render={<Link href="…" />}`, not `asChild`; a `Button` rendering a non-button element needs `nativeButton={false}`; a link styled as a button is `<a className={buttonVariants(…)}>` — `Button render={<a/>}` logs a native-button warning.
- Icons are `lucide-react`. `cn` is the npm package `cn` (`lib/utils.ts` only re-exports it); `components/ui/*` is generated shadcn code — bring a new primitive in with `npx shadcn add <name>` (it writes into `components/ui/`, and Base UI is already installed so most components add no dependency).
- Base UI `Tabs` unmounts inactive panels: keep form state behind tabs in React state (as `CandidateSearch` does with its `draft` object), never rely on the inputs staying mounted.
- `app/**/page.tsx` files are thin wrappers; fetching and state live in the `use client` components under `components/**`, whose GETs always pass `cache: "no-store"`. `next.config.ts` rewrites `/api/*` → `http://127.0.0.1:8000` (override with `BACKEND_URL` before `dev`/`build`) and sets `allowedDevOrigins: ["127.0.0.1"]`. No backend CORS change is needed.
- Next 16 breaks older conventions: read the matching guide in `frontend/node_modules/next/dist/docs/` before writing frontend code. The block in `frontend/AGENTS.md` is auto-regenerated by `next dev` — commit it with your work instead of removing it.

## Git, privacy and docs

- `.gitattributes` sets `* -text` (byte-for-byte). Never enable line-ending normalization (`core.autocrlf`, formatter `end_of_line` settings): it rewrites `tests/fixtures/sample.pdf` and can corrupt it.
- `backend/.env`, `backend/data/`, `backend/extracted_md/`, `backend/archive/` and `backend/or.txt` are gitignored — never commit CV text, PDFs or keys. `app/config.py` loads `.env` with `setdefault`, so shell values win; copy `.env.example` (defaults: `mongodb://localhost:27017`, db `rhai`, `data/uploads`, 10 MiB, `LLM_ENABLED=false`, `LLM_PROVIDER=ollama`, `LLM_MODEL=llama3.1`).
- Mongo-backed scripts, from `backend/`: `uv run python -m scripts.seed` (idempotent, 100 dummy docs), `scripts.process_pdfs`, `scripts.extract_candidates`; the last two take `--interval SECONDS`, and only `extract_candidates --force` refreshes every `done` doc's `candidates` + `candidate_profiles` in place.
- Docs move with the code: when endpoints, statuses or collections change, update `README.md` (including its "Interventions by date" log), `backend/README.md`, `backend/docs/database.md` and the tests. Deeper backend invariants live in `backend/AGENTS.md`; the root `README.md` is the overview.
