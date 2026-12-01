# rx-consensus-india

**A multilingual OCR and clinical intelligence pipeline for EHR digitalization in underserved Indian healthcare settings.**

Many Indian clinics still record care on paper: handwritten prescriptions that mix English drug names, Hindi instructions and Devanagari numerals. No single OCR engine or vision model reads these reliably. This project turns a photo of such a prescription into a structured clinical record, and makes the uncertainty in that record visible:

- several independent readers (four OCR engines and two vision-language models) each read the page;
- one agreement step votes on every field: patient, conditions, medicines with dose and frequency, vitals and allergies;
- a value is accepted only when a majority of readers agree on it. Every other field goes to a human reviewer, with the evidence highlighted on the page.

Everything runs locally: OCR engines on CPU, language models through [Ollama](https://ollama.com). No patient data leaves the machine.

> Research prototype, not a medical device. Agreement scores are not calibrated probabilities, and the evaluation set is small. See [Limitations](#limitations).

![Consensus view: how one field is weighed across readers](docs/screenshots/04-consensus.png)

---

## How it works

```mermaid
flowchart LR
    A[Photo of prescription] --> B[Image conditioning<br/>deskew · shadow flattening]
    B --> C1[docTR<br/>Latin]
    B --> C2[EasyOCR<br/>Hindi]
    B --> C3[PaddleOCR<br/>Devanagari]
    B --> C4[Surya<br/>Hindi + English]
    C1 & C2 & C3 & C4 --> D[MedGemma<br/>field extraction]
    B --> E1[MedGemma<br/>reads the photo]
    B --> E2[Qwen2.5-VL<br/>reads the photo]
    D & E1 --> T1[Translate to English<br/>MedGemma]
    E2 --> T2[Translate to English<br/>Sarvam]
    T1 & T2 --> F[Field agreement<br/>one vote per reader]
    F --> G[Safety checks]
    G --> H[Accepted record<br/>+ review queue]
```

1. **Condition.** The page is converted to grayscale, shadows are flattened, and skew is corrected with a projection-profile search.
2. **Read.** Each of six reading paths extracts the same JSON schema. Four paths go through OCR and then an LLM extractor; two vision models read the photo directly.
3. **Normalize.** Every path's output is translated to English. Drug names are matched against a drug lexicon (Indian brand names included), and units, frequencies ("BD" = "1-0-1" = "twice a day"; weekly ≠ daily), vitals and allergens are normalized so that equivalent readings compare as equal.
4. **Vote.** Each reader casts one vote per field, for a value or for "found nothing". A field is **unanimous**, **majority** (more than half of all readers) or **conflict**. Normalized vote entropy measures how split the vote was.
5. **Decide.** A field is accepted only if it has a majority and its agreement score clears the threshold τ. Everything else goes to review. The browser re-derives every score from the raw votes, so each decision can be checked.
6. **Check.** The accepted record is screened for clinically dangerous readings: a weekly-only drug read as daily, a microgram drug written in mg, a dose above the usual daily maximum, or a drug in a class the patient is allergic to. Checks flag; they never change a value.

## The workbench

| | |
|---|---|
| ![Setup](docs/screenshots/01-setup.png) **Setup.** Choose the page, the reading paths and the input condition. Degrade the photo on purpose (blur, shadow, rotation, JPEG) to test robustness. | ![Execution graph](docs/screenshots/02-graph.png) **Execution graph.** Live status of every step. Click a node to inspect its raw output; toggle steps to run ablations. |
| ![Readings](docs/screenshots/03-readings.png) **Readings.** Every reader's raw answer, field by field, before anything is merged. | ![Consensus](docs/screenshots/04-consensus.png) **Consensus.** The vote, the entropy calculation and the decision for each field, plus the reason readers disagree and OCR evidence on the page. |
| ![Analysis](docs/screenshots/05-analysis.png) **Analysis.** Accuracy against hand-checked answer keys, reader-vs-reader agreement, and whether agreement predicts correctness. | ![Hindi benchmark](docs/screenshots/06-hindi-benchmark.png) **Public benchmark.** The Devanagari readers on real handwritten Hindi words (IIIT-INDIC-HW-WORDS). |

A separate **Line reading** mode detects individual text lines, lets a reviewer verify each one, and extracts fields only from verified text. Values without supporting text on the page are withheld.

## Results

### Demo prescriptions (5 pages, 124 answer-key items)

The pages were generated for this project to cover specific situations: printed English, bilingual, look-alike drug names, dense numbers, and fully Devanagari. Each page has a hand-written answer key in [`samples/demo/`](samples/demo).

| | Accuracy | Wrong values | Invented items |
|---|---|---|---|
| **Consensus (strict majority)** | **81%** (100/124) | **0** of 100 proposed | 1 |
| Best single reader (PaddleOCR) | 92% | 4 | 4 |
| Worst single reader (EasyOCR) | 36% | 12 | 43 |

- **When all readers agreed, the value was correct 24 out of 24 times.** Majority fields were correct 96% of the time.
- **The consensus never proposed a wrong value.** The fields it didn't fill went to review instead of being guessed.
- **The best single reader can only be identified after seeing the answer key**, and its four errors would go undetected.

### Handwritten Hindi on public data (398 words)

Handwritten Hindi is the weakest stage, so it is measured separately on the test split of [IIIT-INDIC-HW-WORDS](https://cvit.iiit.ac.in/research/projects/cvit-projects/iiit-indic-hw-words) (CVIT, IIIT Hyderabad). That split is real handwriting from many writers, labelled by people. The best reader was chosen on a separate dev sample, and the intervals are 95% Wilson intervals.

| Reader | Word accuracy | With vocabulary | CER |
|---|---|---|---|
| PaddleOCR (Devanagari) | 7.0% (4.9–10.0) | 24.4% (20.4–28.8) | 0.53 |
| EasyOCR (Hindi) | 1.3% | 4.3% | 0.85 |
| MedGemma | 1.0% | 4.3% | 1.03 |
| Qwen2.5-VL | 0.8% | 1.5% | 0.97 |
| Surya | 0.0% | 0.0% | 1.17 |

Off-the-shelf readers struggle with unconstrained handwritten Hindi. The readers rarely agree, so the vote abstains on almost every word: it accepted no wrong words, and the 5 it did accept were all correct. The clear next step is a recognizer trained on Indic handwriting, and this benchmark is how its gain will be measured. Full protocol and discussion: [`docs/benchmark-hindi.md`](docs/benchmark-hindi.md).

## Quick start

Requirements: Python 3.12, Node.js 20+, and [Ollama](https://ollama.com) for the model-backed paths.

```bash
git clone https://github.com/anushka-naik/rx-consensus-india.git
cd rx-consensus-india

python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

ollama pull medgemma
ollama pull qwen2.5vl:7b
```

Start the API, then the UI in a second terminal:

```bash
uvicorn api.main:app --port 8000
```

```bash
cd web && npm install && npm run dev
```

Open the URL Vite prints (usually http://127.0.0.1:5173). Pick a demo page in **Setup** and press **Run pipeline**.

**Optional readers.** PaddleOCR and Surya need library versions that conflict with the main environment, so each runs in its own Python 3.11 virtualenv:
- `.paddle-env`: see `requirements-paddle.txt`
- `.surya-env`: see `requirements-surya.txt`

The Qwen path's Sarvam translation needs `requirements-sarvam.txt`. If any of these is missing, the app still starts and only that path reports an error.

**Speed.** A full live run takes several minutes on a laptop. To make demo runs replay in about 2 seconds, pre-compute the demo pages once:

```bash
python scripts/prewarm_demo_cache.py
```

## Evaluation

```bash
pytest api/tests                                   # backend test suite
python scripts/run_hindi_hw_benchmark.py prepare   # download a seeded sample of IIIT-INDIC-HW-WORDS
python scripts/run_hindi_hw_benchmark.py run       # ~75 min, resumable
python scripts/run_hindi_hw_benchmark.py score     # writes data/benchmarks/hindi_hw_results.json
```

The answer-key evaluation reuses the same matching rules as the vote ([`src/pipeline/evaluation.py`](src/pipeline/evaluation.py)). Results appear in the app under **Analysis**.

## Repository layout

```
api/              FastAPI app: block registry, DAG executor, SSE events, cache, benchmarks
src/pipeline/     conditioning, OCR engines, extraction, translation, agreement,
                  drug lexicon, safety checks, evaluation
web/              React + TypeScript workbench (Vite, React Flow)
scripts/          cache pre-warming, OCR workers, Hindi benchmark runner
samples/demo/     demo prescriptions and their answer keys
data/             drug lexicon, benchmark results
docs/             architecture, implementation status, benchmark write-up, demo script
```

## Limitations

- **Votes are correlated.** The four OCR paths share the MedGemma extractor, so the six readers are not independent. The interface says so.
- **Agreement is not calibrated confidence.** The entropy score describes how split the vote was, not a probability of being correct.
- **Small, synthetic end-to-end test set.** Five generated pages show feasibility, not clinical accuracy. No public, labelled dataset of Indian handwritten prescriptions exists.
- **Handwritten Hindi recognition is weak off the shelf** (see above).
- **No structured clinical standard yet.** Dose and quantity share one field, and route and duration are not extracted. FHIR R4 / ABDM output is a planned target, not implemented.

## Documentation

- [Architecture and data flow](docs/architecture.md)
- [Implementation status and limitations](docs/implementation-status.md)
- [Benchmark: handwritten Hindi on public data](docs/benchmark-hindi.md)
- [Demo script](docs/demo-script.md)
- [Original research design](docs/superpowers/specs/2026-09-15-clinical-record-extraction-design.md)

## Acknowledgements

- **OCR engines:** [docTR](https://github.com/mindee/doctr), [EasyOCR](https://github.com/JaidedAI/EasyOCR), [PaddleOCR](https://github.com/PaddlePaddle/PaddleOCR) and [Surya](https://github.com/VikParuchuri/surya).
- **Models:** [MedGemma](https://huggingface.co/google/medgemma-4b-it), [Qwen2.5-VL](https://github.com/QwenLM/Qwen2.5-VL) and [Sarvam-Translate](https://huggingface.co/sarvamai/sarvam-translate).
- **Handwriting data:** IIIT-INDIC-HW-WORDS (S. Gongidi and C. V. Jawahar, ICDAR 2021).

## License

[MIT](LICENSE)
