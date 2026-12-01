# Architecture and Data Flow

The current application is a local FastAPI service and a React/Vite research
workbench. The main full-page pipeline is a fixed directed acyclic graph whose
blocks can be enabled independently. The API streams block state and outputs to
the browser using server-sent events (SSE).

```mermaid
flowchart LR
    IMG[Page image] --> UI[React workbench]
    UI --> API[FastAPI run API]
    API --> COND[Conditioning<br/>grayscale, shadow flatten, deskew]

    COND --> DOCTR[docTR<br/>Latin OCR]
    COND --> EASY[EasyOCR Hindi]
    COND --> PADDLE[PaddleOCR<br/>Devanagari]
    COND --> SURYA[Surya<br/>Hindi + English]

    DOCTR --> TXT[MedGemma extraction<br/>one call per OCR branch]
    EASY --> TXT
    PADDLE --> TXT
    SURYA --> TXT
    COND --> MEDIMG[MedGemma<br/>direct image]
    COND --> QWEN[Qwen2.5-VL<br/>direct image]

    TXT --> LEX[Medication lexicon matching]
    MEDIMG --> LEX
    QWEN --> LEX
    LEX -->|OCR / MedGemma| MEDTRANS[MedGemma translation]
    LEX -->|Qwen| SARVAM[Sarvam translation]
    MEDTRANS --> CMP[Field-level comparison<br/>and conflict diagnosis]
    SARVAM --> CMP

    CMP --> SSE[SSE events]
    API --> SSE
    SSE --> UI
    UI --> REVIEW[Evidence, manual review,<br/>stress tests, experiments]
```

## Main full-page run

1. The browser uploads an image or selects a sample and submits enabled block
   IDs plus an output configuration.
2. FastAPI validates the request, creates a run, and starts graph execution.
   Conditioning and eligible OCR branches run before their dependent
   extraction branches. Independent blocks can run concurrently.
3. OCR text feeds MedGemma extraction. The two photo readers instead read the
   conditioned page directly. Structured output can use a built-in preset or a
   user-edited template.
4. Medication strings may be matched to the local drug lexicon. Translation
   normalizes non-Latin fields for comparison; MedGemma is used for the
   MedGemma/OCR paths and Sarvam for the Qwen path.
5. The agreement block compares successful extracted fields, reports support,
   consensus, and normalized vote entropy, then attaches heuristic explanations
   for disagreements.
6. Results and progress events are streamed to the React UI. The UI records
   reviews and experiment history in browser memory and can export them as JSON.

## Other supporting paths

- **Cache:** raw per-block results are pickled locally under
  `samples/.cache/v<CACHE_VERSION>/`, keyed by image and output configuration
  (conditioning and OCR are shared across templates). Bump `CACHE_VERSION` in
  `api/cache.py` when a change makes earlier results wrong.
- **Line reading:** a separate `/api/segmentation` API detects and reads crops,
  allows manual correction/reordering and crop retries, and extracts fields
  only from explicitly reviewed lines. It is not part of the full-page DAG.
- **Evidence overlay:** OCR text boxes can be highlighted as candidate matches
  to extracted fields. They are not verified field-to-image provenance.

## Important interpretation

The graph expresses selectable processing paths, not independent statistical
votes. All OCR-text paths share MedGemma for extraction, and the system compares
fields rather than aligning and voting over OCR tokens. Entropy is a descriptive
agreement measure, not a calibrated confidence estimate. Neither the graph nor
the UI produces a FHIR bundle.
