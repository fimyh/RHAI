# AGENTS.md

CV-ingestion backend: PDF upload → `202` → worker converts with `markitdown` → markdown stored on
the document and backed up to `extracted_md/` → same worker pass extracts and writes `candidates`
plus the richer `candidate_profiles` document. LLM extraction is optional (`LLM_ENABLED`); no OCR,
auth or CI.

## Commands

```powershell
uv sync                               # after pulling; uv only, never pip/requirements.txt
..\start.bat                          # repo root: mongod (if needed) + worker + API + frontend
uv run uvicorn app.main:app --reload  # API on :8000
uv run python -m app.worker           # separate process; nothing converts without it
uv run pytest                         # full suite, no Mongo needed
uv run pytest tests/test_converter.py # single file
uv run python -m scripts.seed         # 100 dummy candidates + documents; idempotent, needs Mongo
uv run python -m scripts.process_pdfs  # manual one pass; --interval SECONDS repeats until Ctrl+C
uv run python -m scripts.extract_candidates  # backfill converted docs; --interval SECONDS repeats; --force refreshes existing candidates/profiles in place
uv add "<pkg>"                        # quote extras: uv add "markitdown[pdf]"
```

- Python 3.14 pinned in `.python-version` (`requires-python >=3.14`).
- Mongo is the local install at `F:\MongoDB\mongodb\bin\mongod.exe`, data `F:\MongoDB\data` — not
  Docker. Do not add a compose file binding 27017; it would silently serve a different database.
- Env comes from the shell or `backend/.env` (loaded by `app/config.py` with `setdefault`, so shell
  wins); copy `.env.example` to `.env`. `.env` is gitignored. Defaults: `mongodb://localhost:27017`,
  db `rhai`, `data/uploads`, 10 MiB, `LLM_ENABLED=false`, `LLM_PROVIDER=ollama`,
  `LLM_MODEL=llama3.1`, `MD_BACKUP_DIR=extracted_md`, `ARCHIVE_DIR=archive`.

## Invariants

- PyMongo `AsyncMongoClient`, never Motor (deprecated, EOL 2026).
- Conversion/extraction never runs in a request handler. `documents.status` + `claimed_at` are the
  queue — no jobs collection. The worker requeues `converting` docs older than 10 min at startup and
  every 60s; no manual restart needed.
- Import `markitdown` only in `app/converter.py`, behind `DocumentConverter`, so swapping in
  PyMuPDF/Azure DI is a one-file change. `to_markdown` is sync/CPU-bound: call it via
  `asyncio.to_thread`, never from a handler.
- Keep both raw PDF (`storage_ref`) and `markdown` — re-extraction must not re-convert. Uploads
  dedupe by SHA-256 and return the existing document instead of inserting a new one.
- Validate uploads by `%PDF-` magic bytes, not filename or content-type. The batch script does the same
  and skips non-PDFs.
- `scripts/process_pdfs.py` handles PDFs one at a time: it reuses stored markdown, writes
  `data/markdown/<sha256>.md` atomically, and records `discovered`/`convert`/`md_saved`/`db_stored`
  status in `documents.steps`. One DB write per file; a failure is recorded and the loop continues.
- Every workflow step is also appended to `workflow_logs` via `app/workflow_log.py` (API `queued`,
  worker claim/convert/extract, batch and backfill). Events carry `pipeline`, `at`, `duration_ms`
  and optional error/path/reason; unique `{document_id, pipeline, step, at}` makes replay safe.
  Never log CV text there.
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
- `looks_scanned()` (<200 chars) is a heuristic; `markitdown` does not OCR. Calibrate the threshold
  on the client's real corpus. No OCR is implemented; `needs_ocr` documents are left alone.
- After a successful conversion the worker calls `extract_candidates.process_one` in the same pass,
  so `converted` → `extracting` → `done` needs no separate process. `scripts/extract_candidates.py`
  is only a backfill for docs left in `converted` (e.g. a crash between the two writes).
- Extraction uses `build_extractor()`: `LocalMarkdownExtractor` when `LLM_ENABLED=false`, otherwise
  `LLMCVExtractor` (Ollama/OpenRouter, OpenAI-compatible JSON → `CVProfile.model_validate`) wrapped
  in `FallbackExtractor`, which falls back to the offline parser on any LLM error. Keep the LLM HTTP
  code in `app/llm_extractor.py`; never log CV text or the API key. Unknown `CVProfile` scalars stay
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
- The offline parser (`local-markdown-v4`) reads header fields in French and English: birth date
  (`25 mai 1991`, ISO, `dd/mm/yyyy`), age (`31 ans`), marital status (canonical `Married`/`Single`/
  `Divorced`/`Widowed`), city/country (country normalized to English, e.g. `Maroc` → `Morocco`) and
  `source_language` (`fr`/`en` by marker count). It cannot read multi-column table CVs — experiences,
  skills and education stay empty there; that needs `LLM_ENABLED=true`.
- Every extraction is cleaned by `clean_profile` (`app/extraction.py`) before it is stored: bullet
  marks, `@Certified` badges, standalone level qualifiers ("de premier niveau"), one-word action
  verbs ("Analyser") and sentence fragments are dropped, and a value the CV split across table cells
  is merged back. It runs in `process_one`, so `candidates` and `candidate_profiles` stay identical.
  The LLM prompt (`cv-json-v5`) states the same rules so the model returns clean values directly.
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
  skipped. `/candidates` lists legacy items (`?q=&favorite=&archived=&page=&page_size=`;
  `archived=true` lists soft-removed records only); `/candidates/{document_id}/profile`
  serves a reduced `candidate_profiles` view (no phone or date of birth). `PUT` on that path edits
  the same reduced shape and updates both collections in place (protected fields keep their stored
  values); `PATCH /candidates/{document_id}/favorite` persists `favorite` on the candidate;
  `PATCH /candidates/{document_id}/feedback` stores RH-authored `felt_experience`, `rh_judgment` and
  `rh_rating` (0–10) on `candidates` only; the profile GET returns them from there.
  `DELETE /candidates/{document_id}` is a soft remove: `archived`/`archived_at` on all three
  records, PDF and `.md` copies moved to `archive/`; archived docs are skipped by list/profile,
  the worker and backfill. Schema and indexes: `docs/database.md`.
