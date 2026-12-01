# Implementation Status

This is a snapshot of the current code, distinct from the broader target in the
[original research design](superpowers/specs/2026-09-15-clinical-record-extraction-design.md).

| Area | Current state | Boundary / not yet established |
|---|---|---|
| Image conditioning | OpenCV grayscale, shadow flattening, and small-angle deskew (projection-profile search, ±15°; never a quarter turn). | Perspective correction is not implemented; conditioning quality is not benchmarked here. |
| Recognition | docTR, EasyOCR Hindi, PaddleOCR Devanagari, and Surya OCR; MedGemma and Qwen2.5-VL can read images directly. | Engine availability depends on optional local dependencies/models. Handwriting accuracy has not been established by the code alone. |
| Structured extraction | Local Ollama-backed MedGemma with built-in or user-defined JSON templates; Qwen direct-image extraction is also available. | Extraction is experimental and may omit or misread source content. No clinical validation is provided. |
| Translation and terminology | MedGemma/Sarvam translation paths, clinical glossary normalization, and fuzzy drug-lexicon matching (generic synonyms in `data/drug_lexicon_extra.csv`). A lexicon match only replaces the name read when it is typo-close; weaker matches are suggestions. Garbled OCR is kept as read rather than translated. | Translation and lexicon matches may be wrong; matching is not a medication-safety check. |
| Agreement | Field-level normalization (units must match: mg ≠ mcg; frequencies compared as doses per day; allergen synonyms), fuzzy comparisons, support counts, conflict labels, and normalized vote entropy. Each row reports its vote clusters so the UI can re-derive the score. | Not ROVER, token alignment, weighted voting, or targeted VLM adjudication. Agreement is not calibrated confidence and does not prove correctness. |
| Human review and evidence | Candidate OCR overlays, manual field labels/corrections, crop retries, and JSON exports. | OCR matches are candidate evidence, not verified attribution. Review history is in browser memory unless exported. |
| Stress tests and evaluation | Browser-generated blur, shadow, rotation, JPEG, and occlusion variations; optional per-page CER/WER against a supplied transcript. | These tools do not themselves provide a representative benchmark or demonstrate improvements. Manual labels and repeated runs are not independent ground truth. |
| FHIR / ABDM | Not implemented. | No FHIR resources, profile validation, or export path exists. |
| Runtime and persistence | Local demo API, in-memory run state, local result cache, and browser-session experiment history. | Not a production service or durable experiment database. Cache entries can become stale after code/prompt changes. |

## Evidence available in the repository

The backend test suite covers API behavior, graph execution, OCR metadata,
templates, agreement, translation, lexicon matching, conflict diagnosis, and
line segmentation. Sample images and manual review/evaluation workflows are
available for demonstration. These are engineering checks and research tools;
they should not be reported as accuracy results.

## Research claims to validate

Before making performance claims, evaluate on a documented corpus with known
transcripts and field-level ground truth. Separate pages—not crops or repeated
degradation variants—when creating evaluation splits. Measure recognition and
field extraction errors, test whether agreement/entropy predicts errors, and
report the shared-extractor limitation. Any FHIR/ABDM claim requires a
separately implemented and tested mapping and profile-validation stage.

The project design states that the corpus should not contain real patient data.
Verify sample and corpus provenance before publication or external sharing.
