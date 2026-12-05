# RHAI frontend

Next.js + Tailwind + shadcn/ui UI for the backend's CV-ingestion endpoints: login, PDF upload and status, document listing/download, and candidate search, profiles, favorites, RH feedback and soft-archive. Guests get a read-only UI with masked contact details.

```powershell
npm install
npm run dev   # http://localhost:3000
```

Run the repo-root `start.bat` for the whole stack, or start the backend first (worker + API on :8000). `/api/*` is proxied to `http://127.0.0.1:8000` by `next.config.ts`, so no CORS setup is needed. Override with `$env:BACKEND_URL = "http://host:8000"` before `npm run dev` (or before `npm run build` for production).

`npm run build` verifies the production build; `npm test` checks the status-polling stop condition, the candidate search param builder and the completeness score. Stop dev before building: both write `.next`, and concurrent runs corrupt Turbopack's cache (delete `.next` and restart dev to recover).

Pages: `/login` posts to `/api/auth/login`; `components/app-shell.tsx` redirects unauthenticated visits there and hides the sidebar until `GET /api/auth/me` succeeds. Guests get a read-only UI: upload, edit, re-extract, feedback and PDF download are hidden, and contact emails render blurred over the server-masked value. `/` uploads a PDF and polls status; `/documents` lists active documents with a PDF download action; `/candidates`, `/candidates/favorites` and `/candidates/archived` share the candidate table (archived rows are read-only) with a **Quality** column — `n/5` for the fields RH needs (name, email, location, skills, work experience), derived from the API response in `lib/candidates.ts` and never stored, plus `AI n/10` from `quality_score`; `/candidates/filters` is the search engine, a tabbed form covering every criterion the list endpoint accepts and feeding the same table; `/candidates/{documentId}` shows the profile and saves RH notes/rating. Row actions edit via `PUT /profile` or soft-archive via `DELETE` with confirmation. `/workflow` renders workflow stats/logs; `/ai-chat` ("AI Search") turns a sentence into editable filters; `/settings` is a localStorage dark-mode toggle; the sidebar has a Sign out action.
