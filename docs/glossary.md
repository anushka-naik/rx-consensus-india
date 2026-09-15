# Terminology Glossary

Quick-reference glossary for advisor check-ins and paper writing. Organized
by pipeline area.

## OCR/HTR basics

- **OCR (Optical Character Recognition):** reading printed text from images.
- **HTR (Handwritten Text Recognition):** the harder version for handwriting,
  since character shapes vary continuously instead of being fixed fonts.
- **Detection vs. recognition:** most modern OCR is two-stage — *detection*
  finds where text is (draws boxes around words/lines), *recognition* reads
  what's inside each box. docTR, EasyOCR, and PLATTER all work this way.
- **Script vs. language:** script is the writing system (Latin, Devanagari),
  language is the spoken/written language (Hindi and Marathi both use
  Devanagari script but are different languages). This distinction is why
  "Latin-only" OCR fails on Devanagari regardless of which language it is.

## Engines in use

- **docTR:** open-source two-stage OCR library (Mindee). The standard pip
  package is pretrained on Latin script only — confirmed it fails on
  Devanagari input.
- **EasyOCR:** open-source OCR library, ships pretrained recognizers for
  80+ languages including Hindi/Devanagari — used as the working Indic
  fallback.
- **Tesseract, PaddleOCR, TrOCR:** other engines in the planned 7-engine
  bank. Tesseract is a long-standing classical engine (originally HP, now
  Google); PaddleOCR is Baidu's toolkit; TrOCR is Microsoft's
  transformer-based model (the "handwritten" variant is tuned on English
  handwriting specifically).
- **PLATTER:** a 2025 research system (arXiv 2502.06172, likely the same
  IIT Bombay group) for page-level Indic handwriting recognition across 10
  languages — a possible accuracy upgrade over EasyOCR for Devanagari
  handwriting specifically, not yet tried.
- **VLM (Vision-Language Model):** a model that takes images and text
  together (e.g. GPT-4V-class, Claude, Gemini vision models). Used both as
  an OCR "voter" and to adjudicate the hardest cases.
- **MedGemma:** Google's medical-domain-tuned Gemma model, run locally via
  **Ollama** (a tool for running LLMs on your own machine instead of
  calling a cloud API).
- **Quantization (e.g. "Q4_K_M"):** compressing a model's numbers to lower
  precision (4-bit instead of 16/32-bit) so it runs faster and fits in less
  memory — small accuracy cost, big speed win. Matters for the CPU-only
  constraint.

## Consensus / arbitration

- **Ensemble:** running several models on the same input and combining
  their answers instead of trusting one model.
- **ROVER (Recognizer Output Voting Error Reduction):** a classic algorithm
  (from speech recognition) that lines up several different transcriptions
  of the same text word-by-word and votes on the most likely word at each
  position.
- **Vote entropy:** a measure of how much the ensemble disagrees at a given
  point. All engines agreeing = low entropy = high confidence; a split vote
  = high entropy = low confidence. Used as a stand-in for per-field
  confidence.
- **Lexicon-constrained correction:** snapping a recognized word to the
  nearest valid term from a known list (e.g. real drug names) instead of
  trusting raw OCR output — like spellcheck, restricted to a domain
  vocabulary.
- **RapidFuzz:** the Python library doing that fuzzy string matching
  (measuring how close two strings are).
- **Adjudication:** bringing in a stronger model to make the final call,
  but only on the ambiguous cases the rest already flagged — not
  re-running everything.

## Medical terminology/coding

- **NLEM (National List of Essential Medicines):** India's official
  essential-drug list — the vocabulary used for drug-name correction.
- **ICD-10:** the international standard coding system for diagnoses.
- **Sig / sig grammar:** "sig" (from Latin *signetur*) means prescription
  dosing instructions — OD (once daily), BD (twice daily), TDS (three
  times daily), HS (bedtime), PRN (as needed).
- **NER (Named Entity Recognition):** an NLP task — automatically finding
  and labeling things like drug names or conditions inside free text.
- **scispaCy / medspaCy:** NLP libraries with models pretrained
  specifically for biomedical/clinical text NER — the classical baselines
  that MedGemma's LLM-based extraction gets compared against.

## FHIR / interoperability

- **FHIR (Fast Healthcare Interoperability Resources):** the modern
  international standard for structured, exchangeable healthcare data.
  "R4" is the current stable release.
- **FHIR Resources:** FHIR's typed building blocks — Patient, Condition,
  MedicationStatement, Observation, etc., each with a defined schema.
- **fhir.resources:** the Python library that provides these resource
  types as validated objects.
- **ABDM (Ayushman Bharat Digital Mission):** India's national digital
  health infrastructure program.
- **NRCeS:** the Indian body that publishes the official FHIR profiles
  (India-specific constraints on the base FHIR spec) that records must
  validate against under ABDM.
- **Conformance rate:** the percentage of generated FHIR resources that
  pass that validation — a clean, objective metric for the paper.

## Infra/engineering

- **CPU-only:** everything runs on a regular processor, no GPU
  acceleration — much slower for large models, which is why
  small/quantized models matter.
- **Inference vs. training/fine-tuning:** inference = using an
  already-trained model as-is to make predictions; fine-tuning = updating
  its weights on new data. This project is constrained to inference-only.
- **Virtualenv:** an isolated Python environment with its own package
  versions — needed because the 7 OCR engines have conflicting
  dependencies.
- **IRB (Institutional Review Board):** ethics review board for research
  on human subjects/data — not needed here since there's no real patient
  data and no recruited writers.
