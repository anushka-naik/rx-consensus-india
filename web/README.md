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

## Guided demo mode

Click **Guided demo** in the header (or open `http://localhost:5173/?demo`) for a presenter checklist. Each step puts a pulsing numbered label on the control to use next, and says what to click (**Do**) and what to explain (**Say**). Steps tick themselves off when you actually do them (pick a page, choose paths, run, inspect a block, stress test, review a field, open Experiments, optionally read lines). Use **Skip step** to move on without doing one. If the next step is on another tab, that tab is labelled first. The toggle is remembered per browser; the checklist can be collapsed by clicking its title.

## Experimental workbench

A synthetic **printed** prescription is included in `samples/demo/synthetic_printed_smoke_test.png` for exercising the UI. It comes from `scripts/make_placeholder_sample.py` and does not establish handwriting accuracy.

The UI has four workspaces:

- **Pipeline:** existing live graph, branch presets, and per-block output inspection.
- **Stress test:** blur, gradient shadow, rotation, JPEG quality, and a centered occlusion band. The preview and uploaded variation use the same transformation. Rotation expands the canvas to preserve page content. A clean baseline sends the original image bytes. Changing sliders does not start inference; press **Run this variation**.
- **Evidence & review:** compare field votes, inspect candidate OCR boxes on the conditioned page, select a crop by dragging, and run a 2× crop retry through the enabled branches. Crop results remain separate from the original extraction. A whole-page selection button provides a keyboard-accessible fallback. EasyOCR caches created before evidence metadata was added need a live refresh to show boxes.
- **Experiments:** session run history, settings, branch configuration, cache counts, elapsed time, field agreement, manually labeled error statistics, and acceptance/coverage curves. JSON exports include original predictions, current review decisions, and timestamped review events. Export before reloading; the notebook lives in browser memory.

The acceptance slider uses `1 - normalized vote entropy`, requiring a non-null consensus. This is an experimental policy score, not a calibrated probability. Accuracy is computed only from manually labeled predictions; saving a correction counts the original prediction as wrong. Candidate boxes are text matches, not verified provenance, and direct-image extraction does not have box attribution. All extraction paths still share MedGemma; enabling three paths does not introduce a third independent model family. Crop retry is user-triggered and does not automatically alter the original record or generate FHIR.

For comparisons, keep page and enabled branches fixed, distinguish saved replay from live timing, and group all variants of a source page together in any later evaluation split. The notebook does not infer correctness, hallucination, or omission rates without ground-truth labels.

### Stress-test results and output templates

The **Stress test** tab now shows a **Run output** section directly below the input previews, updating as OCR and extraction branches finish. It includes raw OCR text, MedGemma JSON or plain text, failures, field-agreement totals, and links to review and experiment history. Each history row also expands to show its recorded outputs and template.

Open **Output** in the compact run bar to configure the next run. The modal starts with a visual field builder: toggle fields, rename them, select their types, or use **Add field**. Expand a group to configure its children; repeating groups describe lists such as medications. Disabled field definitions remain available to re-enable during the session. **Save settings** applies changes, while Cancel, Escape, or closing the dialog discards the draft. The structured-output switch selects between:

- **On:** select a clinical, medications-only, or patient/vitals preset, or build custom fields with buttons. **Custom JSON** remains available for advanced templates. Keys define output fields; `null` means nullable text. A list must contain one example item (e.g. `[null]` or `[{"name": null}]`). Number and boolean examples specify those types. Missing facts become null or empty lists; example values are not defaults. The API derives a JSON Schema, sends it to Ollama, and validates the result.
- **Off:** OCR remains available and MedGemma returns plain-text transcription without a JSON format constraint. Translation and field agreement are inactive because they operate on structured fields. The template is retained for re-enabling structured output.

Each run and crop retry snapshots its configuration. Extraction/translation caches are partitioned by mode and template; image conditioning and OCR are shared. Custom templates support field review and comparison, but custom lists align by item position (the full clinical preset retains medication-name matching). Re-run the default prewarm script to populate the new structured-output cache namespace; older extraction caches are not reused for the new constrained prompts.

### Slow local inference and timeouts

MedGemma calls share one inference slot per API process; OCR still runs in parallel. Waiting for another model branch happens before the HTTP request, so it does not use up that branch's socket timeout. The UI shows whether a branch is waiting for the model, reading the image, or generating a response (with received-character counts).

The Ollama client streams responses with a 5-second connection timeout, up to 300 seconds of socket inactivity (including vision prefill), and a 600-second generation budget checked between chunks. Queue waiting has a separate 600-second limit. Generation is capped at 2,048 output tokens; truncated or incomplete responses are errors rather than accepted records. An Ollama token-repetition abort or a detected plain-text word/phrase loop triggers an automatic retry: one extra attempt at temperature 0.2, repetition penalty 1.15, a 128-token repetition window and seed 42. Both attempts share the generation time budget; transport errors and output truncation are not retried. If a complex page still stalls, use a smaller crop or turn off the direct-image branch; rerun with saved results enabled to reuse successful branches. Output cache version 4 separates the multi-engine prompts and lexicon changes from prior extraction/translation results. Successful block outputs include inference-attempt sampling and outcome metadata; recovered readings are visibly marked. If both attempts repeat, the branch is unavailable and its incomplete text remains diagnostic only, excluded from agreement. The image-failure card can switch the next run to OCR-only mode: conditioning plus docTR and EasyOCR Hindi, structured output off, all MedGemma/translation/agreement branches off. Templates are retained. This is a real engine fallback, not a claim that sampling changes make MedGemma a reliable reader of blurred Devanagari handwriting. Both repeat-aborted and token-truncated partial results remain unavailable for consensus.

Plain-text streaming also stops early after sustained repetition of a short word or phrase, including Devanagari and text without spaces. This heuristic is disabled for schema-constrained output so repeated JSON shapes and null fields remain valid. Failed degraded runs offer **Run clean baseline**, which reruns the original source without simulated degradation. Neither early termination nor the alternative OCR engines establish transcription accuracy; inspect readings against the source.

### Line reading experiment

Open **Line reading**, choose **Hindi / Devanagari · EasyOCR** or **English / Latin · docTR**, and select **Detect & read lines**. This separate path uses the original upload/sample, unless the option to apply current stress settings is selected. It does not use the full-page conditioning/deskew step. Detection uses EasyOCR's installed CRAFT detector; adjacent detections with sufficient vertical overlap and small horizontal gaps are merged into padded lines. Clear column gutters split reading order; complex layouts, spanning headings, skewed or touching lines require manual inspection. No new checkpoints or cloud services are used.

Each line is recognized independently. Low-scoring or empty readings receive one CLAHE contrast alternative. A crop retry always compares both variants. The higher engine score determines the displayed candidate, and differing alternatives remain visible and flagged for review. Scores are not calibrated accuracy probabilities. Hindi handwriting accuracy remains an open evaluation question; selecting a recognizer that does not support the page script can produce garbage even on clean text.

Click a region or its text row to inspect it. Drag on the page to adjust the selected crop, then **Retry selected crop**. Drag and **Add region as new line** for missed text (including an individual word); move added lines into position using **Move earlier/later**. A failed line does not erase successful siblings. Changes and retries invalidate previous structured results, require fresh review, and retain previous predictions in an audit trail.

Correct line text and explicitly verify/include it before **Extract from reviewed lines**. Extraction uses the global structured template and only included text; the full transcript still shows unreviewed regions and unreadable markers. Source-line IDs identify the extractor input and are not verified per-field attribution. There is no automatic language-model coherence rewrite that can silently replace source text.

Paste a known reference into **Ground-truth transcript** to measure CER and WER on the current OCR predictions before manual corrections. An optional pasted full-page transcript supplies a baseline comparison. Metrics normalize NFC and whitespace, count Unicode code points rather than graphemes, include unreadable markers, and can exceed 100% for insertions. These are per-page evaluation tools, not an assertion of an accuracy improvement. Export includes image SHA-256, dimensions, engine, crop boxes, readings/alternatives, initial transcript, edits, review actions, structured output, and evaluation inputs/results. Line results stay in this workspace while navigating tabs; use **Export evidence** before reloading or starting a new line run. They are separate from the full-page Experiments history.

The line API accepts PNG/JPEG-decodable images up to 20 MB and 20 megapixels, at most 160 lines per page, and explicit pixel-coordinate regions for retries. OCR calls share engine locks with the full-page paths. The existing full-page DAG and its saved-result cache remain available for comparison.


### Multiple photo readers

The pipeline includes MedGemma and Qwen2.5-VL photo-reading branches, alongside the two OCR paths. Use **Read the photo with** to select photo readers; each selected reader has its own extraction and translation outputs and an agreement column. Guided demo mode and line reading are available alongside this picker. **All reading paths** enables all registered readers.

Qwen uses the local Ollama model `qwen2.5vl:7b`. Its translation step uses local Sarvam-Translate (`sarvamai/sarvam-translate`), while MedGemma/OCR extraction paths retain MedGemma translation. Install the optional Sarvam Python dependency with `pip install -r requirements-sarvam.txt` after the base requirements. Sarvam loads its checkpoint on first use, which can download weights if absent. Missing optional dependencies report a translation error for that branch; they do not prevent API startup. This merge does not install packages or download model weights.

Drug lexicon matches and clinical term normalization are included in the translation outputs. Review the original values and lexicon evidence before accepting a proposed normalized drug name. Cache version 4 prevents replaying prior extraction/translation outputs under the updated prompts and lexicon behavior; image conditioning and OCR caches are shared.


### Compact desktop layout

Workspace navigation, the page picker/upload, saved-result preference, and the guided demo live in the left sidebar. Collapse it to an icon rail for more document width. A single 60px run bar contains the workspace title, output-settings button, status, and pipeline run action. Output settings open in a native modal with contained keyboard focus and Escape dismissal. The workspace scrolls independently of the sidebar; on narrow screens the expanded sidebar overlays the workspace. The line-reading results remain mounted when switching workspaces.

Field-builder logic checks: `node --experimental-strip-types --test web/tests/outputFields.test.ts` (Node with TypeScript stripping support). The builder produces the same JSON example-template contract consumed by the API; no backend schema migration is needed.

The latest multi-engine update also adds **Surya** and **PaddleOCR** under **Pipeline → Read the text with**, along with page overlays in block outputs and conflict diagnosis in agreement results. These are full-page OCR branches; the separate Line reading workspace retains its EasyOCR/docTR choices. PaddleOCR needs its `paddleocr`/Paddle runtime packages, and Surya runs through a separate `.surya-env` environment as described by `src/pipeline/ocr_surya.py`. Merging these branches does not install their environments or model weights.

### Installing optional OCR runtimes locally

Both OCR runtimes can use isolated Python 3.11 environments in the worktree:

```sh
python3.11 -m venv .surya-env
.surya-env/bin/python -m pip install -r requirements-surya.txt
python3.11 -m venv .paddle-env
.paddle-env/bin/python -m pip install -r requirements-paddle.txt
```

The API uses `.paddle-env/bin/python` automatically when present; otherwise PaddleOCR retains its in-process import path. Both workers retain loaded models between requests. The Paddle worker consumes its prediction iterator inside the isolated process and returns the same text/region evidence as the other OCR engines. Restart the API after installing these runtimes. Their initial model loads may download weights into the standard local model caches. The environments are ignored by Git, and the app's base `.venv` packages do not need to be changed.

### Line-first extraction and Output

The workspace opens on **Line reading**. Detect/read lines, inspect their order and crops, then choose Qwen or MedGemma for **text-only** field extraction. **Extract draft from all lines** includes unreviewed OCR; **Extract from reviewed lines** includes only explicitly verified, nonempty lines. Both send ordered text, line IDs and original-image boxes, without a full-page image. The existing full-page pipeline remains a separate comparison.

**Output** shows the current line transcript, extraction and full-page comparison outputs. Line edits, crop retries, reordering and new reads invalidate the line extraction. Each extraction records its model, template, input lines, review policy and inference attempts; downloads retain that snapshot. Structured output off leaves the transcript available.

Extracted scalar values must occur in the source text (case, digit-script and separator normalization). Unsupported values become null, with the original proposal retained in source-support details. Boolean interpretations are withheld. A source occurrence does **not** validate the OCR or the field assignment; incorrect OCR can still produce a matching value. No automatic translation or date repair is applied to line-first extraction. Evaluate recognition against a reference transcript rather than treating model agreement as accuracy.
