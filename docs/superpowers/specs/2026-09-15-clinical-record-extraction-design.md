# Structured EHR Extraction via Heterogeneous Arbitration and Transformation

**Status:** Approved for implementation planning
**Date:** 2026-09-15
**Team:** Anushka (S0–S2 + data), Om (S3–S5 + terminology)
**Timeline:** 4 weeks, CPU-only

## 1. Overview & Goals

A multi-model consensus pipeline that converts photographs of handwritten
Indian clinical records into validated FHIR R4 bundles. The core research
claim: an ensemble of paradigm-diverse OCR/HTR engines, arbitrated via
alignment + weighted voting + lexicon-constrained correction + targeted VLM
adjudication, produces more reliable structured extraction than any single
engine — and per-token vote entropy is a usable proxy for per-field
confidence, gating what's safe to auto-export to FHIR vs. what needs human
confirmation.

Deliverable: a working pipeline plus a research paper reporting per-field
accuracy, the entropy/error-rate correlation, and FHIR/ABDM conformance
rate.

## 2. Hard Constraints

- No GPU — all inference is CPU-only (except the two frontier VLMs, called
  via API).
- No model training or fine-tuning — inference only, pretrained
  checkpoints/APIs as-is.
- No recruited human writers.
- No real patient data — therefore no IRB.

## 3. Data & Corpus

- ~20–30 clinical records, handwritten and photographed by Anushka and Om
  themselves.
- Freeform layout — no fixed template or labeled field boxes. Content and
  field placement follow realistic (messy) Indian OPD-prescription
  conventions, at the authors' discretion.
- Content is predominantly English-language clinical shorthand (NLEM drug
  names, ICD-10 conditions, sig grammar — OD/BD/TDS/HS/PRN, vitals), with
  occasional vernacular-script content (e.g. patient names) appearing
  anywhere on the page — not confined to a fixed region.
- Ground truth is known by construction (the authors wrote the records),
  used directly for per-field accuracy scoring.
- Deliberate handwriting variation (pen, speed, care taken) during writing,
  to avoid the corpus being artificially uniform.

**Disclosed limitations (paper):** small N (~20–30 docs) limits statistical
power; a two-writer handwriting distribution limits generalization claims.
Both are stated explicitly as threats to validity rather than treated as
solved.

## 4. Pipeline Architecture

### S0 — Conditioning
OpenCV-based: perspective rectification, deskew, shadow flattening,
adaptive binarization. Output: a cleaned page image per document.

### S1 — OCR Bank
Seven pretrained recognizers run in parallel, each in its own virtualenv
behind a JSON subprocess interface (dependency conflicts across libraries
rule out a shared environment):

1. Tesseract 5
2. EasyOCR
3. PaddleOCR
4. TrOCR-base-handwritten
5. PLATTER (arXiv 2502.06172) or doctr `indic`/`ihtr` branch — Indic HTR
6–7. Two frontier VLMs via API

Mixed paradigms (classical, CNN/RNN, transformer, VLM) are chosen so
failure modes are as uncorrelated as possible — the premise the paper's
arbitration claim rests on.

**Script routing:** since layout is freeform, there is no fixed crop for
vernacular content. Instead, EasyOCR runs first as a cheap "scout" pass
over the full page (it already does detection + multi-script recognition).
For each detected region, its output is checked against Unicode ranges for
Devanagari/Telugu/Tamil blocks. Regions flagged non-Latin are additionally
routed to PLATTER/doctr-Indic + one VLM; all regions (flagged or not)
still go through the standard bank so the general arbitration path is
unaffected. This adds one sequential pass ahead of the rest of S1, with no
new model and no training.

### S2 — Arbitration
1. ROVER-style alignment + weighted voting across the bank's outputs,
   emitting per-token vote entropy.
2. Lexicon-constrained correction via RapidFuzz against: the NLEM drug
   list, an 80-condition ICD-10 index, a sig grammar (OD/BD/TDS/HS/PRN,
   x5d), and vitals regex with plausibility bounds.
3. VLM adjudication restricted to high-entropy spans only (not a full
   second pass — keeps API cost bounded).

### S3 — Extraction
Schema-constrained JSON (patient, conditions, medications, vitals,
allergies), with per-field confidence propagated from S2's entropy.
Baselines for comparison: scispaCy `en_ner_bc5cdr_md` and medspaCy.

### S4 — FHIR
`fhir.resources` builds Patient, Condition, MedicationStatement,
Observation resources, validated against NRCeS ABDM R4 profiles.
Conformance rate is reported as a headline metric.

### S5 — UI
Streamlit, confidence-gated: fields below the confidence threshold are
blocked from export until a human confirms them.

## 5. Phased Implementation

The full design above (7-engine bank, VLM adjudication, lexicon
correction, FHIR/ABDM validation, confidence-gated UI) is the target
architecture, but it is not the build order. Given advisor check-ins and
the need to demonstrate progress early, implementation proceeds in
phases against a walking skeleton rather than building each stage to
full spec before the next starts:

- **Phase 1 (MVP / first demo):** S0 conditioning (OpenCV deskew +
  binarization) feeding a single OCR engine — plain pretrained docTR
  (`ocr_predictor`, `pretrained=True`) — on a handful of photographed
  samples, with raw recognized text as output. No ensemble, no
  arbitration, no VLM, no FHIR mapping yet. Purpose: prove the
  input→OCR path works end-to-end on real photographs and gives a
  concrete artifact to show.
- **Phase 2:** expand S1 to the full 7-engine bank (including script
  routing) and build out S2 arbitration (ROVER voting + lexicon
  correction first; VLM adjudication is the last piece added within
  this phase, per the earlier decision to defer VLM work — see Section
  6 below).
- **Phase 3:** S3 extraction, S4 FHIR/ABDM validation, S5 UI, per the
  design in Section 4.

VLM usage stays part of the target design (S1 bank slot + S2 adjudication,
per Section 4) but is explicitly deferred out of Phase 1 and early Phase 2
work — specific sourcing (local vs. API) is still open, see Section 9.

## 6. De-risking Plan (Week 1)

Two feasibility spikes run before the rest of the pipeline depends on
their outcome:

1. **Indic HTR checkpoint availability.** Confirm PLATTER (or the doctr
   `indic`/`ihtr` branch) actually has downloadable pretrained weights,
   and benchmark CPU inference speed per page. If neither yields a usable
   CPU-inference checkpoint, the Indic leg of S1/S2 needs to be
   re-scoped — this is a hard go/no-go before S1 is built out fully.
2. **Script-routing heuristic sanity check.** Spot-check the EasyOCR
   Unicode-routing heuristic on a handful of hand-written mixed-script
   samples to confirm it doesn't systematically miss vernacular regions
   (e.g. because a badly-mangled region reads as ASCII-ish).

If spike 1 fails, fall back options (to be decided at that point, not
pre-committed): drop the Indic leg and narrow the paper's scope to
English-language records, or substitute a different pretrained Indic HTR
checkpoint if one surfaces during the spike.

**Spike 1 status (2026-09-15):** confirmed vanilla `python-doctr`
(PyPI) is Latin-script only — tested against a real handwritten
Devanagari sample and it fabricated plausible-looking Latin garbage
rather than failing loudly. As a fast fallback (not yet the final S1
Indic leg), EasyOCR's pretrained Hindi model was tried on the same
sample: it produced genuine Devanagari output with partial but real
accuracy (several words recognizable, e.g. "वंदे मातरम्" / "सुजलाम्
सुफलाम्" came through close to correct) — CPU-only, no training,
`pip install easyocr`. This de-risks "does any usable Indic HTR path
exist" but doesn't close the spike: EasyOCR's Devanagari model is
printed-text-oriented, so PLATTER / the doctr `indic`/`ihtr` branch
remain worth trying for a handwriting-specific accuracy upgrade when
there's time; EasyOCR is the safe fallback if that doesn't pan out.
Prototype: `src/pipeline/ocr_indic_easyocr.py`.

## 7. Team & Timeline

- **Anushka — S0–S2 + data:** document conditioning, the OCR bank
  (including script routing), arbitration, and authoring the corpus.
- **Om — S3–S5 + terminology:** schema extraction, FHIR/ABDM mapping and
  validation, Streamlit UI.
- Week 1 spikes should run in parallel with early corpus writing, so S1
  isn't built against an unverified assumption about Indic HTR
  availability.

## 8. Validation & Success Metrics

- Per-field precision/recall against self-authored ground truth
  (patient, conditions, medications, vitals, allergies).
- Correlation between S2 vote entropy and actual per-field error rate —
  the core consensus-hypothesis claim.
- FHIR/ABDM R4 profile conformance rate.
- Ensemble-composition ablation (e.g. accuracy vs. number of engines) if
  time allows — not committed, since corpus size is small enough that
  full-bank runs are cheap.

## 9. Non-Goals / Out of Scope

- No model training or fine-tuning of any component.
- No general document layout detection — freeform layout is handled via
  the S1 script-routing heuristic, not a layout model.
- No fixed-template mode — considered and explicitly rejected in favor of
  realism (see Section 3).
- No handling of documents outside the English + occasional-vernacular
  content profile described in Section 3 (e.g. fully vernacular running
  text was not designed for).

## 10. Open Risks to Monitor

- Indic HTR checkpoint/CPU-speed feasibility (Section 6, spike 1) — the
  single highest-impact unknown in the design.
- VLM sourcing is not yet finalized — discussed direction is local Ollama
  vision model(s) filling the S1 bank slot(s) (free, reproducible, fine
  for ensemble diversity) with one frontier API VLM reserved for S2's
  high-entropy adjudication (where reader strength matters most), but
  this hasn't been confirmed or added to Section 4/6 yet. Since VLM work
  is deferred to Phase 2 (Section 5), this can be settled after the
  advisor check-in rather than blocking it.
- If a frontier API VLM is used anywhere, note cost, rate-limit, and
  reproducibility considerations for the paper (model versions can
  change over time); worth pinning specific model versions/dates in the
  eventual writeup.
- Small corpus and two-writer distribution limit how strongly
  generalization claims can be stated (disclosed, not solved).
