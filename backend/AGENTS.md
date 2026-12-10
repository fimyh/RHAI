# AGENTS.md

CV-ingestion backend: PDF upload → `202` → worker converts with `markitdown` → markdown stored on
the document and backed up to `extracted_md/` → same worker pass extracts and writes `candidates`
plus the richer `candidate_profiles` document. LLM extraction is optional (`LLM_ENABLED`); auth is a
JWT cookie over a `users` collection; OCR is an optional local fallback (`OCR_ENABLED`, `--extra ocr`).
CI (`.github/workflows/ci.yml`) runs `uv run pytest` and
`npm run build` + `npm test` on push and pull request.

## Commands

```powershell
uv sync                               # after pulling; uv only, never pip/requirements.txt
uv sync --extra ocr                   # adds the local OCR fallback (rapidocr, pypdfium2, onnxruntime)
..\start.bat                          # human launcher only; its cmd /k windows fail from the agent harness
uv run uvicorn app.main:app --reload  # API on :8000
uv run python -m app.worker           # separate process; nothing converts without it
uv run pytest                         # full suite, no Mongo needed
uv run pytest tests/test_converter.py # single file
uv run python -m scripts.seed         # 100 dummy candidates + documents; idempotent, needs Mongo
uv run python -m scripts.process_pdfs  # manual one pass; --interval SECONDS repeats until Ctrl+C
uv run python -m scripts.extract_candidates  # backfill converted docs; --interval SECONDS repeats; --force refreshes existing candidates/profiles in place
uv run python -m scripts.check_extraction  # read-only quality gate over the live corpus; exits 1 on a shell candidate
uv run python -m scripts.create_user <username> <password> [--role admin|recruiter|guest|<custom>]  # create or reset a login; needs Mongo
uv run python -m scripts.clean_all --yes  # wipe ALL documents/candidates/profiles/workflow_logs/audit_logs and every .pdf/.md file (incl. archive); needs Mongo
uv add "<pkg>"                        # quote extras: uv add "markitdown[pdf]"
```

- Python 3.14 pinned in `.python-version` (`requires-python >=3.14`).
- Mongo is the local install at `F:\MongoDB\mongodb\bin\mongod.exe`, data `F:\MongoDB\data` — not
  Docker. Do not add a compose file binding 27017; it would silently serve a different database.
- Env comes from the shell or `backend/.env` (loaded by `app/config.py` with `setdefault`, so shell
  wins); copy `.env.example` to `.env`. `.env` is gitignored. Defaults: `mongodb://localhost:27017`,
  db `rhai`, `data/uploads`, 10 MiB, `LLM_ENABLED=false`, `LLM_PROVIDER=ollama`,
  `LLM_MODEL=llama3.1`, `MD_BACKUP_DIR=extracted_md`, `ARCHIVE_DIR=archive`, `OCR_ENABLED=false`,
  `OCR_DPI=200`.

## Invariants

- Auth is a stateless HS256 JWT in an HttpOnly `rhai_session` cookie (`app/auth.py`), backed by
  `users` (unique `username`, PBKDF2 hash, `role`) and `roles` (unique `name`, `permissions[]`).
  `app/main.py`'s middleware gates everything except `/health`, `/auth/login`, `/docs`, `/redoc` and
  `/openapi.json`, and also accepts `Authorization: Bearer`. `app/rbac.py` owns the nine permissions
  (`view`, `view_pii`, `edit`, `upload`, `erase`, `view_archived`, `view_workflow`, `ai_search`, `manage_users`) and the built-in `admin`/`recruiter`/`guest`
  sets, seeded into `roles` at startup with `$setOnInsert` so an admin's edits survive. A permission
  added to `PERMISSIONS` is not retro-granted: stored role docs keep their list until an admin checks
  it on the Roles tab. The token
  carries the role **and** its permissions, plus a `ver` claim compared on every request with
  `users.token_version`. Editing a role's permissions bumps `token_version` for every user holding
  it; editing a user (role or password) bumps that user. The old session then gets a `401` and must
  sign in again; deleting a user also locks their token out at once. Guards are permission-based
  (`require_permissions("edit")`, `"upload"`, `"erase"`, `"view_archived"`, `"view_workflow"`, `"ai_search"`, `"manage_users"`), never role names; the built-in
  defaults keep today's behaviour: `guest` has `view` only, `recruiter` has `view`/`view_pii`/`edit`/`upload`/`ai_search`,
  `admin` adds `erase`/`view_archived`/`view_workflow`/`manage_users`. PII masking keys on `view_pii`: `app/masking.py` masks `email`
  in list/profile responses and scrubs free text (summary, responsibilities), `?email=`/`?phone=`
  answer `403`, `q` skips the email clause, the PDF download is `403`, and `original_filename` is
  `None`. Masking is response-side only — stored records keep the real values. `AUTH_SECRET` defaults
  to a dev value — set it in `.env`; rotating it invalidates every session. `secure=False` is a
  localhost-HTTP shortcut. Create logins with `scripts/create_user.py` (`--role` takes any existing
  role, built-in or custom); never hard-code one. Admins can also manage logins and roles over HTTP:
  `app/routers/users.py` serves `GET`/`POST /users` and `PATCH`/`DELETE /users/{username}`,
  `app/routers/roles.py` serves `GET`/`POST /roles` and `PATCH`/`DELETE /roles/{name}`, both behind
  `require_permissions("manage_users")`. The user list never returns `password_hash`, refuses a
  self-delete, refuses changing your own role to one without `manage_users`, and caps usernames at
  64 chars; built-in roles cannot be deleted, `admin` cannot lose `manage_users`, and a role still
  assigned to a user cannot be deleted.
- PyMongo `AsyncMongoClient`, never Motor (deprecated, EOL 2026).
- Conversion/extraction never runs in a request handler. `documents.status` + `claimed_at` are the
  queue — no jobs collection. The worker requeues `converting` docs older than 10 min at startup and
  every 60s; no manual restart needed. After `MAX_ATTEMPTS` (3) stale claims the document becomes
  `failed` with `error="max attempts reached (3)"` instead of looping — a poison PDF would otherwise
  starve the queue. `attempts` counts claims, so the cap is checked in `requeue_stale`, not on upload.
- Import `markitdown` only in `app/converter.py`, behind `DocumentConverter`, so swapping in
  PyMuPDF/Azure DI is a one-file change. `to_markdown` is sync/CPU-bound: call it via
  `asyncio.to_thread`, never from a handler.
- Keep both raw PDF (`storage_ref`) and `markdown` — re-extraction must not re-convert. Uploads
  dedupe by SHA-256 and return the existing document instead of inserting a new one.
- Validate uploads by `%PDF-` magic bytes, not filename or content-type. The batch script does the same
  and skips non-PDFs.
- `scripts/process_pdfs.py` handles PDFs one at a time: it reuses stored markdown, writes
  `data/markdown/<sha256>.md` atomically, and records `discovered`/`convert`/`md_saved`/`db_stored`
  (plus `ocr` when the fallback runs) status in `documents.steps`. One DB write per file; a failure
  is recorded and the loop continues. A stored doc is only skipped when its text is long enough, so
  running it after enabling OCR re-reads the existing `needs_ocr` corpus in place (no re-conversion).
  Re-storing reused text keeps a `done` document `done`; only OCR-replaced text goes back to
  `converted`, so the extractor re-runs on the new text.
- Every workflow step is also appended to `workflow_logs` via `app/workflow_log.py` (API `queued`,
  worker claim/convert/extract, batch and backfill). Events carry `pipeline`, `at`, `duration_ms`
  and optional error/path/reason; unique `{document_id, pipeline, step, at}` makes replay safe.
  Never log CV text there.
- `audit_logs` (`app/audit.py`) is the user-action trail, separate from `workflow_logs`: the auth
  middleware records every authenticated request, reads included (method, path, status, IP), and
  `POST /auth/login` records both success and failure with the attempted username. Query strings and
  bodies are never stored (PII); `/auth/me`, `GET /documents/{id}` (upload poll) and `GET /audit/logs`
  are the only skips, so polling cannot flood the trail. `GET /audit/logs` and the `/audit` page read
  it behind `manage_users`; `scripts.clean_all` wipes it.
- `CVProfile` scalars stay optional (`T | None = None`); never invent a value in a default, or you
  fabricate a candidate. Capture every CV section present, including `certifications`. Never log CV
  text (PII). Re-extraction uses `scripts/extract_candidates.py --force`, which updates the candidate
  and profile in place with `$set` (never delete/reinsert), preserving `_id`, `document_id` and
  `created_at`.
- `app/profiles.py` projects one extraction result into `candidate_profiles` (one document per
  `document_id`, richer nested `contact`/`work_experience`/`metadata` schema). Do not run a second
  LLM call for it. `process_one` writes `candidate_saved` and `profile_saved` from the same
  `CVProfile`; a missing profile is backfilled even when the legacy candidate already exists.
  `date_of_birth` and work dates are stored as UTC `datetime`; unknown values stay `None`. Country is
  stored in English (`Maroc` → `Morocco`) and `is_current` is always a boolean.
- `looks_scanned()` (<200 chars) is a heuristic; `markitdown` does not OCR. Calibrated on the current
  corpus: converted documents yield either 0-151 chars (a scan, or a page with a few words) or
  2989+ (a real CV), so 200 sits in an empty gap — do not "fix" a false positive by raising it
  without re-measuring. The fallback is `app/ocr.py`: `build_ocr()` returns a `RapidOcrEngine` only
  when `OCR_ENABLED=true` (and logs instead of crashing when the `ocr` extra is missing), and both
  the worker and the batch script call it only on `looks_scanned()` text. It renders pages with
  pypdfium2 at `OCR_DPI` and reads them with RapidOCR (ONNX, no network); the recovered text replaces
  `documents.markdown` with `converter="rapidocr"` and an `ocr` step, then the *same* extractor runs.
  The worker first persists `steps.ocr.status="running"` so pollers (the upload page's workflow
  queue, fed by `DocumentResponse.converter`/`steps`) can show OCR while it reads — seconds per page.
  Never let OCR write candidate fields or add a second LLM call; text still short, or OCR
  off/failed, ends in `needs_ocr` and the UI says "not enough text", never "OCR required". The worker
  never re-queues `needs_ocr` rows: after enabling OCR, run `scripts/process_pdfs.py` to re-read the
  existing corpus.
- After a successful conversion the worker calls `extract_candidates.process_one` in the same pass,
  so `converted` → `extracting` → `done` needs no separate process. `scripts/extract_candidates.py`
  is only a backfill for docs left in `converted` (e.g. a crash between the two writes).
- Extraction uses `build_extractor()`: `LocalMarkdownExtractor` when `LLM_ENABLED=false`, otherwise
  `LLMCVExtractor` (Ollama/OpenRouter, OpenAI-compatible JSON → `CVProfile.model_validate`) wrapped
  in `FallbackExtractor`, which falls back to the offline parser on any LLM error. Transient statuses
  (402/429/5xx) are retried twice, honouring `Retry-After`, before that fallback runs, and the raised
  error carries the HTTP status plus body — a bare `HTTPStatusError` once sent the whole corpus to
  the offline parser without saying why. `--force` then refuses to overwrite a stored extraction when
  the fallback ran (`FallbackExtractor.used_fallback`), so a provider outage cannot downgrade the
  corpus; read the `extract: skipped` step to see it. Keep the LLM HTTP code in `app/llm_extractor.py`;
  never log CV text or the API key. Unknown `CVProfile` scalars stay
  `None` — never guess a value. Candidates are written with `document_id` unique plus
  `extraction_model`/`prompt_version` from the extractor actually used. `usage.total_tokens` from the
  LLM reply is stored on `documents.tokens_used` (0 for the offline parser) and returned by
  `GET /documents/{id}`.
- `CVProfile.quality` (`cv-json-v5`) is the model's rubric read of the CV as a document: `score`
  (int, clamped to 0-10 by a field validator), `verdict`, `gaps[]`, `flags[]`. It rides the same
  extraction call — never add a second one — reaches `candidates` through `model_dump`, is not
  projected into `candidate_profiles`, and the profile GET merges it back from `candidates` like the
  RH feedback fields. `PUT /profile` rebuilds the candidate from `CVProfile.model_validate`, so an RH
  edit preserves it. The offline parser leaves it `null`, which the UI shows as "Not assessed". The
  prompt must keep judging the document only: no age, photo, marital status, nationality or other
  protected characteristic, and no claim of competence, seniority or honesty.
- OpenRouter requests send `reasoning: {"effort": "none"}`. Without it its models spend the whole
  token budget thinking and return an empty body, the extractor raises and the offline parser
  silently takes over. `LLM_PROVIDER` must match `LLM_MODEL` (`openrouter/*` vs a local Ollama tag).
  A router model (`openrouter/free`) gives a different extraction on every run — pin a model when
  the data must be reproducible.
- Natural-language search (`app/nl_filters.py`, `POST /candidates/chat`, guarded by
  `require_permissions("ai_search")`) now implements a **RAG-style flow**: the LLM generates filters
  from the conversation, the backend executes the search via `_filter_query`, then a second LLM call
  (`summarize_results`) summarizes the matching candidates. The endpoint returns `{reply, filters,
  candidates, summary, total}` in one request — the frontend shows the conversation, a summary, and a
  pre-loaded `CandidatesTable` (no second API call). `chat_search` and `summarize_results` share the
  `LLMJSONClient` plumbing. When adding a filter key, add it to `TEXT_FIELDS`/`NUMBER_FIELDS`/
  `DATE_FIELDS` in `nl_filters.py` and to `_filter_query` in `candidates.py`.
- The offline parser (`local-markdown-v4`) reads header fields in French and English: birth date
  (`25 mai 1991`, ISO, `dd/mm/yyyy`), age (`31 ans`), marital status (canonical `Married`/`Single`/
  `Divorced`/`Widowed`), city/country (country normalized to English, e.g. `Maroc` → `Morocco`) and
  `source_language` (`fr`/`en` by marker count). It cannot read multi-column table CVs — experiences,
  skills and education stay empty there; that needs `LLM_ENABLED=true`.
- Every extraction is cleaned by `clean_profile` (`app/extraction.py`) before it is stored: bullet
  marks, `@Certified` badges, standalone level qualifiers ("de premier niveau"), one-word action
  verbs ("Analyser") and sentence fragments are dropped, a value the CV split across table cells is
  merged back, and `country` goes through `canonical_country`. It runs in `process_one`, so
  `candidates` and `candidate_profiles` stay identical.
  The LLM prompt (`cv-json-v5`) states the same rules so the model returns clean values directly.
- `canonical_country` (`app/extraction.py`) is the only country mapping: `clean_profile` (both
  collections) and the `country=` filter use it. Do not add a second table or normalize in a
  projection — when `candidates` kept the CV's `Maroc` and only `candidate_profiles` stored
  `Morocco`, `GET /candidates?country=Morocco` silently returned nothing. Unknown values pass
  through unchanged; a country is never guessed from a city. Every text criterion is built by
  `_rx`, which folds case and accents (`Fes` matches `Fès`, `ingenieur` matches `Ingénieur`).
- `scripts/extract_candidates.py --force` refreshes every `done` document (it excludes the ids it
  already handled); it does not stop after the first one.
- The worker does not hot-reload. After changing `app/` or `scripts/`, restart
  `uv run python -m app.worker`; the API (`uvicorn --reload`) reloads by itself. A worker still on
  old code writes `candidates` but no `candidate_profiles`.
- `app/md_backup.py` writes an atomic `extracted_md/<sha256>.md` copy after every successful
  conversion (worker and backfill), independent of extraction success. This is separate from the
  batch-only `data/markdown/<sha256>.md`.

## Tests / current state

- `uv run pytest` needs no Mongo: API tests use `ASGITransport` (lifespan skipped) and
  worker/API/batch/extraction DB calls are patched to `tests/fakes.py`. Live runs and seed still need Mongo.
- `tests/test_converter.py` guards the markitdown → pdfminer/pdfium chain; assert on content, not
  exact whitespace.
- The worker finishes each converted doc (candidate stored, status `done`); `needs_ocr` docs are
  skipped unless OCR is enabled. `/candidates` lists legacy items (`?q=&favorite=&archived=&page=&page_size=`;
  each item also carries `converter` read from `documents` in one extra query per page, so the UI can
  flag OCR-extracted candidates —
  `archived=true` lists soft-removed records only and needs `view_archived`); `/candidates/{document_id}/profile`
  serves a reduced `candidate_profiles` view (no phone or date of birth). `PUT` on that path edits
  the same reduced shape and updates both collections in place (protected fields keep their stored
  values); `PATCH /candidates/{document_id}/favorite` persists `favorite` on the candidate;
  `PATCH /candidates/{document_id}/feedback` stores RH-authored `felt_experience`, `rh_judgment` and
  `rh_rating` (0–10) on `candidates` only; the profile GET returns them from there.
  `DELETE /candidates/{document_id}` is a soft remove: `archived`/`archived_at` on all three
  records, PDF and `.md` copies moved to `archive/`; archived docs are skipped by list/profile,
  the worker and backfill. `DELETE /candidates/{document_id}/erase` is the hard path and works on
  archived rows too: delete `documents`, `candidates`, `candidate_profiles`, their `workflow_logs`,
  and unlink `storage_ref`, `md_backup_ref`, `md_storage_ref`, `data/uploads/<sha>.pdf`,
  `extracted_md/<sha>.md` and `archive/<sha>.pdf|.md`. Do not add a timer that purges
  `retention_until` (`created_at + RETENTION_DAYS`, default 730) — deletion stays explicit.
  `/workflow/logs` + `/workflow/stats` + `/workflow/uploads` (`app/routers/workflow.py`) read the
  log/documents; `/workflow/logs` needs `view_workflow` while `/workflow/stats` and
  `/workflow/uploads` stay open for the dashboard; `_id` is never
  serialized. Schema and indexes: `docs/database.md`.
- `GET /documents/{id}` now returns `converter` and `steps` (`DocumentStep`: status/at/error/reason/path/chars); `_to_response` in `app/routers/documents.py` re-stamps naive Mongo times as UTC. The worker writes `steps.ocr.status="running"` before OCR and overwrites it with `done` + `chars` after; the frontend Queue (shadcn `Trace`) derives stages from these real steps: OCR item appears only when OCR ran ("Recovering text with OCR" → "N chars recovered"); text-layer PDFs show 5 items, no OCR row. Tests: `test_get_document_exposes_converter_and_steps` + worker running-marker probe in `test_process_recovers_scanned_text_with_ocr` (156 passed).
