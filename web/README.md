# Pipeline demo frontend

Throwaway demo UI for the Phase 1/2 pipeline (see
`docs/superpowers/specs/2026-09-22-pipeline-demo-web-app-design.md`).
Not the target S5 UI.

## Running locally

Two servers, in two terminals, from the repo root:

    # Terminal 1 -- API
    source .venv/bin/activate
    uvicorn api.main:app --reload --port 8000

    # Terminal 2 -- frontend
    cd web
    npm run dev

Open http://localhost:5173. The Vite dev server proxies `/api/*` to
`http://localhost:8000` (see `vite.config.ts`).

MedGemma extraction blocks require a local Ollama server running the
`medgemma` model (`ollama pull medgemma`); if it's not running, those
two blocks turn red with the connection error instead of blocking the
rest of the run.
