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

## Demo day: pre-cached sample pages

CPU-only OCR + MedGemma is slow, so pre-run the demo pages once and
replay them live:

1. Put photographed pages (`.png`/`.jpg`) in `samples/demo/`.
2. With Ollama running, from the repo root:

       python scripts/prewarm_demo_cache.py

   It prints each block's status per page; anything that errors will
   run live (and may fail again) during the demo.
3. In the UI, pick a page from the dropdown (`· cached` = every block
   is pre-computed) and hit Run. Cached blocks replay in a few hundred
   ms each and are labelled `done · cached`.

Untick "Use cached results" to recompute live (fresh results overwrite
the cache). Uploaded files are cached too, keyed by image hash, so
re-running the same upload is instant. The cache has no automatic
invalidation: after changing pipeline code or prompts, run the prewarm
script with `--refresh`.

The "Field agreement" block is never cached -- it's cheap and compares
whatever extractions ran, so toggle extractors on/off to show how
agreement changes. Enable the EasyOCR Hindi branch for three-way
agreement.

The "Translate → English" layer runs MedGemma once per extraction that
contains non-Latin text (names are transliterated, instructions
translated, drug names/doses/abbreviations kept as-is) so the agreement
step compares like with like. Extractions already in English pass
through without a model call. The agreement panel shows the summary
before vs. after translation.
