# Benchmark: handwritten Hindi words (public data)

**Question.** How well do the pipeline's Devanagari readers read real handwritten Hindi, and does
the agreement vote tell us which readings to trust?

**Answer, in one line.** Not well yet. Only PaddleOCR reads handwritten Hindi usefully (7% of words
exactly right; 24% with a vocabulary). The other four readers almost never succeed, so the vote
rarely forms a majority. When it does, it has been right every time, but that is 5 of 398 words.
Handwritten Hindi is the stage to improve next, and this benchmark is how that improvement will be
measured.

## Data

**Source.** IIIT-INDIC-HW-WORDS, Hindi: real handwriting by many writers, one word per image, with
a human transcription. From CVIT, IIIT Hyderabad (S. Gongidi and C. V. Jawahar, *IIIT-INDIC-HW-WORDS:
A Dataset for Indic Handwritten Text Recognition*, ICDAR 2021).
- Original: <https://cvit.iiit.ac.in/research/projects/cvit-projects/iiit-indic-hw-words>
- Copy used: <https://huggingface.co/datasets/c3rl/IIIT-INDIC-HW-WORDS-Hindi>

**Sample.** A seeded random sample (seed 2026) of 100 words from the validation split (dev) and
400 from the official test split (12,869 words). Three crops were left out of the scores for every
reader, because MedGemma looped on them twice and returned nothing.

The images are not in the repository. `scripts/run_hindi_hw_benchmark.py prepare` downloads them
into `data/raw/` (gitignored).

## Protocol (fixed before scoring)

- **Each reader runs through the same function the app uses.** The readers are EasyOCR (Hindi),
  PaddleOCR (Devanagari), Surya, Qwen2.5-VL and MedGemma. docTR is not run, because its recognizer
  has no Devanagari characters.
- **Input.** Crops are converted to grayscale and given a white margin, and are otherwise unchanged.
  Resizing them was checked on dev only and gave no consistent gain.
- **Normalization.** Unicode NFC, zero-width joiners removed, Devanagari characters only, no spaces.
  This is applied to predictions and labels alike.
- **Vote.** The app's rule: one vote per reader, weight 1, and "no answer" counts as a vote. A word
  needs more than half of all readers.
- **Best single reader.** Chosen on dev and scored on test, so it is not picked in hindsight.
- **Two conditions:**
  - *Open vocabulary*: readings are scored as returned.
  - *Closed vocabulary*: each reading is snapped to the nearest word, by edit distance, in the split's
    full vocabulary (6,843 test words). This is the standard "full lexicon" setting, and it is what
    the app does when it snaps a drug name to its drug list. There is no threshold, so nothing is tuned.
- **Statistics.**
  - 95% Wilson intervals for accuracies.
  - 95% bootstrap intervals for mean CER, the character error rate (edit distance ÷ length of the
    true word).
  - Exact McNemar test for the combined rule against the best reader.

## Results (test, n = 398)

| Reader | Word acc. (open) | 95% CI | CER (open) | Word acc. (lexicon) | 95% CI | Answered | Median s/word |
|---|---|---|---|---|---|---|---|
| PaddleOCR (Devanagari) | **7.0%** (28) | 4.9–10.0% | **0.53** | **24.4%** (97) | 20.4–28.8% | 377 | 0.83 |
| EasyOCR (Hindi) | 1.3% (5) | 0.5–2.9% | 0.85 | 4.3% (17) | 2.7–6.7% | 299 | 0.32 |
| MedGemma | 1.0% (4) | 0.4–2.6% | 1.03 | 4.3% (17) | 2.7–6.7% | 359 | 2.11 |
| Qwen2.5-VL | 0.8% (3) | 0.3–2.2% | 0.97 | 1.5% (6) | 0.7–3.3% | 67 | 4.77 |
| Surya | 0.0% (0) | 0.0–1.0% | 1.17 | 0.0% (0) | 0.0–1.0% | 8 | 0.20 |

| Decision rule | Open: decided | Open: accuracy | Lexicon: decided | Lexicon: accuracy |
|---|---|---|---|---|
| **Strict majority (used)** | 0 (0%) | — | 5 (1.3%) | **5/5 = 100%** (CI 57–100%) |
| Present-only majority | 1 (0.3%) | 0/1 | 22 (5.5%) | 14/22 = 64% (CI 43–80%) |
| Consensus, else PaddleOCR | 398 | 7.0% | 398 | 24.4% |
| Some reader is right (upper bound) | | 9.5% | | 28.9% |

The combined rule ties PaddleOCR alone exactly (McNemar p = 1.0). It adds no correct words, because
the vote almost never forms.

## What this shows

1. **The readers fail in different ways.**
   - Surya answers in English or returns nothing on isolated Hindi words.
   - Qwen often answers in Bengali script or digits; the app's transcription prompt does not name the
     script.
   - MedGemma substitutes a plausible Hindi word or name ("पुजारी" for "प्रभारी").
   - PaddleOCR is often a character or two off ("राजस्भानी" for "राजस्थानी").
2. **The vote abstains instead of guessing.** The readers rarely produce the same word, so on 393 of
   398 words the vote has no majority and sends the word to review. It did not accept a single wrong
   word. This is the same fail-safe behaviour as the full-Devanagari demo page (46% coverage, 0 wrong).
3. **When it does accept a word, it has been right (5/5).** But with five words the interval is wide
   (57–100%), so this supports the claim only weakly.
4. **A vocabulary helps a lot** (PaddleOCR goes from 7% to 24%). Prescription Hindi is mostly a small
   vocabulary of instructions (सुबह, रात, खाने के बाद, दिन में दो बार), so this is the realistic setting
   for the app.
5. **This is a word-recognition test, not prescription understanding.** The words are general Hindi
   vocabulary, not medical terms. Models trained on this dataset report far lower error rates; the
   readers here are used off the shelf, without training on handwriting.

## What would improve it (each one measurable with this harness)

- **Add a recognizer trained on Indic handwriting.** For example, fine-tune PaddleOCR's Devanagari
  recognizer on the training split (69,853 words), or add CVIT's Indic HTR models. This is the
  biggest expected gain. It would also give the vote a second competent reader, which is what lets
  agreement actually filter errors.
- **Name the script in the vision-model prompt** ("Devanagari Hindi") for Hindi regions.
- **Use a clinical Hindi vocabulary** (dosage instructions, timings, units) for snapping. This is the
  analogue of the drug lexicon.

Any of these changes reading behaviour, so each should be checked against the demo pages and this
benchmark before it is adopted.

## Reproduce

```bash
python scripts/run_hindi_hw_benchmark.py prepare --dev 100 --test 400   # downloads ~510 MB
python scripts/run_hindi_hw_benchmark.py run      # ~75 min on an M-series Mac; resumable
python scripts/run_hindi_hw_benchmark.py score    # writes data/benchmarks/hindi_hw_results.json
```

The results appear in the app under **Analysis → Hindi handwriting (public data)**. The scoring
code is `src/pipeline/word_benchmark.py`, tested in `api/tests/test_word_benchmark.py`.
