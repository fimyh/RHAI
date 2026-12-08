# Database schema

MongoDB, database name `rhai` (env `MONGO_DB`). Seven collections; everything else is embedded.

```mermaid
erDiagram
    DOCUMENTS ||--|| CANDIDATES : "extracted into"
    DOCUMENTS ||--|| CANDIDATE_PROFILES : "rich profile"
    DOCUMENTS ||--o{ WORKFLOW_LOGS : "logs steps"
    CANDIDATES ||--o{ EXPERIENCES : embeds
    CANDIDATE_PROFILES ||--o{ WORK_EXPERIENCE : embeds
    CANDIDATES ||--o{ EDUCATION : embeds
    CANDIDATES ||--o{ LANGUAGES : embeds
    CANDIDATES ||--o{ CERTIFICATIONS : embeds

    DOCUMENTS {
        ObjectId _id PK
        string sha256 UK "dedupe key"
        string original_filename
        string content_type
        int size_bytes
        string storage_ref "local path or GridFS id"
        string status "queued|converting|converted|needs_ocr|extracting|done|failed"
        int attempts
        string error
        string converter "markitdown|rapidocr|azure_di"
        string markdown "converted text, null until done"
        string md_storage_ref "sibling .md copy in data/markdown (batch only)"
        string md_backup_ref ".md backup in extracted_md (worker/backfill)"
        int tokens_used "usage.total_tokens from the LLM extraction; 0 for the offline parser"
        bool archived "soft-removed; worker and backfill skip it"
        date archived_at
        object steps "discovered|convert|ocr|md_saved|db_stored|md_backup_saved|extract|candidate_saved: {status, at}"
        date claimed_at "stale-job detection"
        date created_at
        date updated_at
        date retention_until "created_at + RETENTION_DAYS (default 730); informational, nothing purges"
    }

    WORKFLOW_LOGS {
        ObjectId _id PK
        ObjectId document_id FK
        string sha256
        string pipeline "api|worker|batch|backfill"
        string step "queued|converting|convert|md_backup_saved|status|extract|candidate_saved|..."
        string status "done|failed|skipped|updated|converted|needs_ocr|..."
        date at
        int duration_ms "ms since previous event, when known"
        int attempt
        string error
        string path
        string reason
    }

    USERS {
        ObjectId _id PK
        string username UK
        string password_hash "pbkdf2_sha256$iterations$salt$hash"
        string role "references ROLES.name"
        date created_at
        date updated_at
    }

    ROLES {
        ObjectId _id PK
        string name UK "lowercase slug; admin|recruiter|guest are built-in"
        array permissions "subset of view, view_pii, edit, upload, erase, view_archived, view_workflow, ai_search, manage_users"
        bool builtin "seeded at startup, cannot be deleted"
        date created_at
        date updated_at
    }

    AUDIT_LOGS {
        ObjectId _id PK
        date at
        string username "actor; the attempted username on a failed login"
        string role "actor role; null when the login failed"
        string method "GET|POST|PUT|PATCH|DELETE; HEAD/OPTIONS are skipped"
        string path "no query string; can carry document ids"
        int status "response status code"
        string ip
    }

    CANDIDATES {
        ObjectId _id PK
        ObjectId document_id FK,UK
        string full_name
        string email
        string phone
        string location
        string city
        string country "canonical English (Maroc -> Morocco) via canonical_country; the country= filter maps the same way"
        array links "linkedin, github, portfolio"
        array skills "string list"
        string summary
        array certifications "embedded, see below"
        string extraction_model
        string prompt_version
        object quality "AI read of the document: score 0-10, verdict, gaps[], flags[]; null offline"
        bool favorite "persisted by PATCH /candidates/{document_id}/favorite"
        string dedupe_key "sha256 of email (else phone digits); same person across re-saved PDFs"
        string duplicate_of "document_id of the oldest active row with the same dedupe_key; null"
        string felt_experience "RH-authored, PATCH /candidates/{document_id}/feedback"
        string rh_judgment "RH-authored, PATCH /candidates/{document_id}/feedback"
        int rh_rating "0-10, PATCH /candidates/{document_id}/feedback"
        bool archived "soft-removed; hidden from list/profile"
        date archived_at
        date created_at
        date updated_at
    }

    CANDIDATE_PROFILES {
        ObjectId _id PK
        ObjectId document_id FK,UK
        string sha256
        string full_name
        string first_name
        string last_name
        date date_of_birth
        int age_at_time_of_resume
        string marital_status
        object contact "email, phone, location {city, country}"
        array work_experience "embedded, see below"
        array skills
        string summary
        array links
        array education
        array certifications
        array languages
        object metadata "source/extracted language, imported_at, schema/model/prompt versions"
        bool archived "soft-removed; hidden from list/profile"
        date archived_at
        date created_at
        date updated_at
    }

    EXPERIENCES {
        string company
        string title
        string start "YYYY-MM"
        string end "YYYY-MM or null"
        bool current
        string description
        object location "city, country"
        array responsibilities
    }

    WORK_EXPERIENCE {
        string job_title
        string company
        object location "city, country"
        date start_date
        date end_date
        bool is_current
        array responsibilities
    }

    EDUCATION {
        string institution
        string degree
        string field
        string start "YYYY-MM"
        string end "YYYY-MM or null"
    }

    LANGUAGES {
        string language
        string level "A1..C2 or native, as written in the CV"
    }

    CERTIFICATIONS {
        string name
        string issuer
        string date "as written in the CV"
        string identifier "e.g. certification id"
    }
```

## Indexes

Created at API startup by `app.db.ensure_indexes()`.

```js
documents:  { sha256: 1 } unique
            { status: 1, created_at: 1 }     // worker claim scan
candidates: { document_id: 1 } unique
            { email: 1 }                      // not unique: reapplications
            { skills: 1 }                     // multikey, skill filter
candidate_profiles: { document_id: 1 } unique
                    { contact.email: 1 }
                    { skills: 1 }
                    { work_experience.company: 1 }
workflow_logs: { document_id: 1, pipeline: 1, step: 1, at: 1 } unique  // event dedupe
               { step: 1, status: 1, at: -1 }                         // metrics scans
users:        { username: 1 } unique                                  // login lookup
roles:        { name: 1 } unique                                      // role lookup
audit_logs:   { at: -1 }                                              // newest-first page
```

## Why it is shaped this way

1. **`documents`, `candidates` and `candidate_profiles` are separate.** Conversion succeeds or fails independently of extraction; the worker claims rows by `status`; re-extraction after a prompt change must not touch the file record. `candidates` remains the legacy list/read model; `candidate_profiles` is the richer per-document projection written from the same extraction result (no second LLM call).
2. **Experiences/education/languages are embedded.** Always read with the candidate, bounded in size (~3-8 entries), never queried alone.
3. **`markdown` is stored on the document.** Saves re-converting on every prompt iteration and gives an audit trail. The worker/backfill also write an atomic `.md` backup to `extracted_md/<sha256>.md` (`md_backup_ref`); the batch workflow separately writes `data/markdown/<sha256>.md` and reuses stored markdown when that copy is missing, so it never re-converts.
4. **`steps` records per-step status.** `scripts/process_pdfs.py` writes `discovered`, `convert`, `md_saved` and `db_stored`; the worker writes `md_backup_saved`; both add `ocr` when the optional OCR fallback runs on a short text layer; the extraction pass (shared with `scripts/extract_candidates.py`) merges in `extract`, `candidate_saved` and `profile_saved`. Each has a timestamp; a failure stores partial status instead of losing it.
5. **Candidates and profiles come from one LLM extraction with an offline fallback.** After a successful conversion the worker runs the same extraction pass as `scripts/extract_candidates.py` in that pass: `build_extractor()` uses `LLMCVExtractor` when `LLM_ENABLED=true` (Ollama by default, OpenRouter by env), asks for JSON matching `CVProfile.model_json_schema()` — covering contact details, summary, skills, every experience/education/certification/language entry — validates with `CVProfile.model_validate`, and writes the legacy candidate plus `app/profiles.py`'s richer `candidate_profiles` projection. A failed LLM call falls back to `LocalMarkdownExtractor`; `extraction_model` and `prompt_version` record which extractor ran. That same reply also carries `quality` — the model's rubric read of the document (`score` clamped to 0-10, `verdict`, `gaps`, `flags`) — which `app/profiles.py` does not project, so it lives on `candidates` only and the profile GET merges it from there; the offline parser leaves it `null`, and it judges the document, never the person. It never invents a value, so unknown `CVProfile` scalars stay `null`, and it never re-converts the PDF or re-extracts a doc that already has both records. `needs_ocr` documents have no usable text layer; with `OCR_ENABLED=true` the worker renders the pages and re-reads them locally (`app/ocr.py`) before extraction, otherwise they are left alone.
6. **Re-extraction is an in-place update.** `scripts/extract_candidates.py --force` reads stored markdown for `done` documents and refreshes their candidate and profile with `$set`: `_id`, `document_id` and `created_at` are preserved, and `updated_at` is bumped. A failed refresh leaves the existing records intact and the document `done`; there is no delete/insert path for an existing candidate or profile.
7. **Delete is a soft remove.** `DELETE /candidates/{document_id}` sets `archived`/`archived_at` on the document, candidate and profile, and moves the raw PDF plus both `.md` copies into `archive/`. No record is dropped. List/profile, worker claims and backfill all skip archived documents so a refresh cannot resurrect them.
8. **Erasure is a hard remove, including archived records.** `DELETE /candidates/{document_id}/erase` deletes the document, candidate, profile and its `workflow_logs`, after unlinking every copy it can name: `storage_ref`, `md_backup_ref`, `md_storage_ref`, `data/uploads/<sha>.pdf`, `extracted_md/<sha>.md`, and `archive/<sha>.pdf|.md`. It is the GDPR path — archive is reversible, erasure is not — and there is no confirmation step to undo.
9. **`retention_until` is a deadline, not a job.** Uploads store `created_at + RETENTION_DAYS` (default 730); the documents table shows it. Nothing purges automatically: an expired CV is erased by an explicit call, never by a timer that could delete the wrong record.
10. **`workflow_logs` is append-only.** `app/workflow_log.py` mirrors `documents.steps` into one event per step, plus `queued`/`converting` and a final `status` event. Each event carries `pipeline`, `at`, `duration_ms` (since the previous event) and optional `error`/`path`/`reason`, so counts, success rates and step latencies can be queried without touching the queue. Unique `{document_id, pipeline, step, at}` makes replay safe. No CV text is logged. `GET /workflow/logs` and `/workflow/stats` read it; erasure is the only delete.
11. **`audit_logs` is the user-action trail, separate from the pipeline.** `app/audit.py` inserts one row per authenticated request — reads included, so profile consultations and searches are visible — plus per login attempt; `/auth/me`, the upload status poll and the audit page's own read are skipped so noise cannot bury real actions. No query string or body is stored, so filters and CV text never land there. `GET /audit/logs` and the `/audit` page read it behind `manage_users`, and `scripts/clean_all` is the only wipe.

No `jobs` collection: `status` + `claimed_at` on `documents` is the queue. `users` holds only
credentials and a role name; `roles` holds the permission sets (`view`, `view_pii`, `edit`, `upload`, `erase`, `view_archived`, `view_workflow`,
`ai_search`, `manage_users`) and the three built-ins are seeded at startup without overwriting admin edits. There
are no per-resource grants. Sessions are JWTs carrying the role, its permissions and a `ver` claim
checked against `users.token_version`. There is no sessions collection, but a role/permission edit
bumps every holder's `token_version` (and a user edit bumps that user), so old tokens are rejected
until the next login. PII
masking is applied on the way out for roles without `view_pii` — stored records are never rewritten.
