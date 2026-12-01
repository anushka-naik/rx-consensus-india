# Demo script (about 12 minutes)

Before you start:

- API on :8000, UI on http://127.0.0.1:5173, Ollama running.
- **Replay cached results** stays ticked, so every run finishes in about 2 seconds.
- Each page needs only one run. Analysis → **All demo pages** needs no run at all.

Every number below comes from the current saved results. If you re-run a page live, the
models can differ slightly; say so if anyone asks.

---

## 1. The problem (30 s): Setup, page `demo2_bilingual`

**Click:** Setup → Sample page → `demo2_bilingual · answer key · cached`.

**Say:** "This is a photographed Indian prescription: printed Hindi letterhead, handwritten
English medicine names, and frequencies in Hindi. We want structured fields (patient,
conditions, medicines with dose and frequency, vitals, allergies) and we want to know
*which ones we can trust*."

## 2. The method (1 min): Setup → Reading paths

**Click:** **All** in Reading paths. Point at the table.

**Say:** "No single model is reliable on these pages, so six independent reading paths each
read the page: four OCR engines feeding an LLM extractor, and two vision models reading the
photo directly. Each path gets exactly one vote per field, and all weights are 1.

"One honest caveat, which is also on screen: the four OCR paths share the same extractor,
MedGemma, so their votes are correlated."

**Click:** **Run pipeline**, and point at Fig. 1 lighting up.

## 3. Raw outputs, nothing merged (1.5 min): Readings

**Click:** **Next: Readings**, then the **Field × reader** table.

**Say:** "Before anything is combined, here is every engine's raw answer. Green is in the
majority, red dissents, a dash means the reader found nothing. Devanagari OCR is mostly
empty here; it's a Hindi-only reader on a page with English medicine names."

**Click:** **Per reader** → a card → its OCR text / English / Drug lexicon tabs.

**Say:** "Every intermediate result can be inspected: the raw OCR text, the extracted fields,
the translation, and which drug-list entry each name matched."

## 4. How a field is weighed, verifiably (2 min): Consensus, page `demo3_lookalike_drugs`

**Click:** Setup → `demo3_lookalike_drugs` → **Run pipeline** → **Consensus**.

**Say (Weighing method panel):** "The rule is written out in full: normalize, group
matching readings, one vote each, majority decides, and normalized vote entropy measures how
split the vote was. Two rules matter clinically: 50 mg never matches 50 mcg, and 'once a
week' never matches 'once a day'."

**Click:** Table 2 → **Medications · Methotrexate · Frequency**.

**Say:** "Methotrexate is taken weekly; taking it daily by mistake is a known cause of fatal
overdoses. Four readers say *once a week*. The docTR path produced garbage ('7UIE N 1 CR')
and is simply outvoted. Under Computation you can see the vote, the entropy formula with the
actual numbers, and a green check: the browser recomputed the score from the votes and it
matches what the pipeline reported. Nothing is a black box."

**Click:** **Medications · Thyronorm (Levothyroxine) · Dose** → unanimous **50 mcg**.

**Say:** "50 *micrograms*. All five readers agree, and the unit is part of the comparison."

## 5. Accuracy against the answer key (2.5 min): Analysis

**Click:** **Analysis** → **This run**.

**Say:** "I wrote an answer key for each demo page. On this page the consensus gets 27 of 27
answer-key items right. Fig. 4 shows which readers agree with each other: Devanagari OCR
agrees with nobody, so we can spot a reader failing on a page *without* an answer key.
Table 5 shows every field, ✓ or ✗, for every reader."

**Click:** **All demo pages**. Read the stat row from left to right.

**Say:**
- "Five pages, 124 answer-key items."
- "Consensus accuracy is **81%**, and its **precision is 100%**: it proposed 100 values and
  **none were wrong**. It invented 1 item, against 45 for the worst single reader."
- "The best single reader, PaddleOCR, reaches 92%, but it gets **4 values wrong and invents
  4**, and you could only have picked it after seeing the answer key (Table 6)."
- "Fig. 9 answers the research question: does agreement predict correctness? Unanimous
  fields were right **24 of 24** times and majority fields **96%** of the time. Raising τ
  trades coverage for accuracy."
- "Table 6 is an ablation. A more lenient voting rule gets 88% accuracy but invents 6 items.
  We keep the strict rule because, for clinical data, an empty field that a person fills in
  is safer than an invented one."

**The honest framing (say it, it's a strength):** "Five synthetic pages is a feasibility
result, not a benchmark. The confidence intervals are wide. The answer keys and the scoring
code are both in the repository, so anyone can rerun them."

## 5b. Public data: handwritten Hindi (2 min): Analysis → Hindi handwriting (public data)

**Click:** **Analysis** → **Hindi handwriting (public data)**.

**Say:** "Handwritten Hindi is the weakest stage of the pipeline, so we tested it on public,
human-labelled data: the IIIT-INDIC-HW-WORDS Hindi test split from IIIT Hyderabad, with real
handwriting from many writers. We drew a seeded random sample of 400 words, chose the 'best single
reader' on a separate dev sample, and scored the test sample once, with 95% confidence intervals."

**Point at the stat row and Fig. 10:** "Off the shelf, only PaddleOCR reads handwritten Hindi
usefully: 7% of words exactly right, and its character error rate of 0.53 means it gets about half
the characters. The other readers are near zero. Surya answers in English, and Qwen often answers in
Bengali script."

**Click:** **Closed vocabulary (lexicon)**. "Prescriptions use a small Hindi vocabulary, so we also
score the standard lexicon setting, which is what we already do for drug names. PaddleOCR rises to
24%."

**Point at Fig. 11 and Table 8:** "Because the readers rarely give the same word, the vote almost
never forms a majority. It sends 393 of 398 words to review and accepts no wrong word. The 5 it
accepted were all correct, though five is too few to claim much. This is the same fail-safe
behaviour as on the Devanagari page."

**Honest framing (say it):** "This is our weakest stage, and the benchmark makes that measurable.
The next step is a recognizer trained on Indic handwriting. This harness will tell us exactly how
much it helps. These are general Hindi words, not medical terms, and no public labelled Indian
handwritten-prescription dataset exists, which is why the end-to-end test uses generated pages."
Full numbers: `docs/benchmark-hindi.md`.

## 6. Where it struggles, and why that's still useful (1.5 min): `demo5_full_devanagari`

**Click:** Setup → `demo5_full_devanagari` → **Run pipeline** → **Readings** → Field × reader.

**Say:** "Fully Devanagari, including Devanagari numerals: the hard case. Consensus accuracy
drops to 46%, and that's expected. What matters is that it **fails safe**: the readers
disagree, so the fields go to review instead of being filled in wrongly."

**Point at:** **Vitals · Blood pressure**. Two readers say *140/10*, four say *980/90* or
*980/60*: a conflict, so no value is proposed. Then **Metformin · Dose**, where readers split
500 mg vs 400 mg (Devanagari ५ = 5 vs ४ = 4). The consensus abstains instead of guessing.

**Say:** "And MedGemma reading this photo directly invents drug names ('Mektonidine'). This
is exactly why a single model can't be trusted, and why the vote helps."

**Point at the Checks panel** (any page): "After the vote, the proposed record goes through
clinical safety checks: a weekly-only drug read as daily, a microgram drug written in mg, a dose
above the usual daily maximum, or a drug in a class the patient is allergic to. They only raise
flags; they never change a value. The panel also says what would have been flagged if we had
trusted any single reader alone."

**Point at the field list:** "Items that only one reader listed at all, such as OCR noise read
as a medicine name, are folded away under *Show N items listed by only one reader*. They never
reach a consensus, so hiding them changes no decision; it just keeps the review list short."

## 7. Human review (1 min): Consensus

**Click:** a red **Conflict** field → *Evidence on the page* (the OCR boxes light up) →
type the correct value → **Save correction**.

**Say:** "Fields that don't reach agreement go to a person, with the evidence highlighted on
the page. Corrections are kept next to the original prediction, never overwritten, and can be
exported as an audit trail."

## 8. Stress test (1 min, optional)

**Click:** Setup → `demo1_english_printed` → Input condition → **Phone photo** → **Run
pipeline**, then **Experiments**.

**Say:** "We degrade the photo on purpose (blur, shadow, rotation) and compare runs in the
log. Note that a degraded image isn't cached, so this run is live and takes a few minutes. Do
it last, or skip it."

---

## Likely questions

- **"Isn't 81% low?"** — It's 81% *coverage at 100% precision*. The other 19% are flagged
  for review, not filled in wrongly. The best single reader gets 92% coverage but makes errors
  you can't detect.
- **"Why not just use the best model?"** — You can't know which one is best on a new page
  without an answer key. Fig. 5 (agreement with the majority) is how the system detects a
  failing reader without one.
- **"Are the votes independent?"** — No, and the UI says so: the OCR paths share MedGemma.
  Reader-reliability weighting is the natural next step.
- **"How were the answer keys made?"** — By hand, per page (`samples/demo/*.truth.json`). On
  `demo5`, the image itself renders BP as 140/10 (the digit glyph matches the "1" in the
  date); the key records the intended 140/90. Two readers that read the pixels faithfully are
  therefore scored wrong on that field.
