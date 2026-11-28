# RHAI frontend

Minimal Next.js + Tailwind + shadcn/ui UI for the backend's implemented endpoints: health, PDF upload and document status.

```powershell
npm install
npm run dev   # http://localhost:3000
```

Run the repo-root `start.bat` for the whole stack, or start the backend first (worker + API on :8000). `/api/*` is proxied to `http://127.0.0.1:8000` by `next.config.ts`, so no CORS setup is needed. Override with `$env:BACKEND_URL = "http://host:8000"` before `npm run dev` (or before `npm run build` for production).

`npm run build` verifies the production build; `npm test` checks the status-polling stop condition.

The `/candidates` page lists the backend's extracted candidates; `/workflow`, `/ai-chat` and `/settings` are still `ComingSoon` stubs. No auth UI yet.
