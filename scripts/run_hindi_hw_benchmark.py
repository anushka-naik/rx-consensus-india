"""Benchmark the app's Devanagari readers on real handwritten Hindi words.

Dataset: IIIT-INDIC-HW-WORDS (Hindi), CVIT, IIIT Hyderabad
(Gongidi & Jawahar, ICDAR 2021). Parquet copy:
https://huggingface.co/datasets/c3rl/IIIT-INDIC-HW-WORDS-Hindi. The images
are not redistributed in this repository; `prepare` downloads them into
data/raw/ (gitignored).

Protocol (fixed before scoring):
  * dev  = a seeded random sample of the official validation split,
    used only to choose the "best single reader";
  * test = a seeded random sample of the official test split, scored once.
  * Each reader is called through the same function the app uses.
  * Word crops are converted to grayscale and given a white margin, because
    the OCR engines expect to detect text on a page. They are not otherwise
    conditioned (the page deskew is meant for full pages).

Usage, from the repo root with Ollama running:

    python scripts/run_hindi_hw_benchmark.py prepare --dev 100 --test 400
    python scripts/run_hindi_hw_benchmark.py run          # resumable
    python scripts/run_hindi_hw_benchmark.py score

`run` appends to data/raw/iiit_hw_hindi/predictions.jsonl and skips work
already done, so it can be stopped and restarted. `score` writes
data/benchmarks/hindi_hw_results.json, which the Analysis view shows.
"""

from __future__ import annotations

import argparse
import json
import random
import sys
import time
import urllib.request
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "src"))

import cv2  # noqa: E402
import numpy as np  # noqa: E402

from pipeline.word_benchmark import normalize, score_items  # noqa: E402

RAW = ROOT / "data" / "raw" / "iiit_hw_hindi"
OUT = ROOT / "data" / "benchmarks" / "hindi_hw_results.json"
MANIFEST = RAW / "manifest.json"
PREDICTIONS = RAW / "predictions.jsonl"
HF = "https://huggingface.co/datasets/c3rl/IIIT-INDIC-HW-WORDS-Hindi/resolve/main/data/{}-00000-of-00001.parquet"
SEED = 2026
MARGIN = 24

READERS = {
    "easyocr": "EasyOCR (Hindi)",
    "paddle": "PaddleOCR (Devanagari)",
    "surya": "Surya",
    "qwen": "Qwen2.5-VL",
    "medgemma": "MedGemma",
}


def _reader_fn(key: str):
    if key == "easyocr":
        from pipeline.ocr_indic_easyocr import run_indic_ocr

        # A detector may split one word into boxes; join them in reading order.
        return lambda img: "".join(e[1] for e in sorted(run_indic_ocr(img)["raw"], key=lambda e: e[0][0][0]))
    if key == "paddle":
        from pipeline.ocr_paddle import run_paddle_ocr

        return lambda img: "".join(r["text"] for r in sorted(run_paddle_ocr(img)["regions"], key=lambda r: r["bbox"][0][0]))
    if key == "surya":
        from pipeline.ocr_surya import run_surya_ocr

        return lambda img: "".join(r["text"] for r in sorted(run_surya_ocr(img)["regions"], key=lambda r: r["bbox"][0][0]))
    if key == "qwen":
        from pipeline.extraction_qwen import transcribe_image_qwen

        return lambda img: transcribe_image_qwen(img)["text"]
    if key == "medgemma":
        from pipeline.extraction_medgemma import read_plain_text

        return lambda img: read_plain_text(image=img)["text"]
    raise KeyError(key)


def prepare(dev: int, test: int) -> None:
    import pyarrow.parquet as pq

    RAW.mkdir(parents=True, exist_ok=True)
    items = []
    for split, k, tag in (("validation", dev, "dev"), ("test", test, "test")):
        path = RAW / f"{split}.parquet"
        if not path.exists():
            print(f"downloading {split} split ...")
            urllib.request.urlretrieve(HF.format(split), path)
        table = pq.read_table(path)
        rows = sorted(random.Random(f"{SEED}:{split}").sample(range(table.num_rows), k))
        crop_dir = RAW / "crops" / tag
        crop_dir.mkdir(parents=True, exist_ok=True)
        for idx in rows:
            rec = table.slice(idx, 1).to_pylist()[0]
            data = np.frombuffer(rec["image"]["bytes"], np.uint8)
            img = cv2.imdecode(data, cv2.IMREAD_GRAYSCALE)
            img = cv2.copyMakeBorder(img, MARGIN, MARGIN, MARGIN, MARGIN, cv2.BORDER_CONSTANT, value=255)
            file = crop_dir / f"{split}-{idx}.png"
            cv2.imwrite(str(file), img)
            items.append({"id": f"{split}-{idx}", "split": tag, "row": idx, "truth": rec["text"],
                          "file": str(file.relative_to(ROOT))})
    MANIFEST.write_text(json.dumps({"seed": SEED, "margin": MARGIN, "items": items}, ensure_ascii=False, indent=1))
    print(f"prepared {len(items)} crops -> {MANIFEST.relative_to(ROOT)}")


def _done() -> set[tuple[str, str]]:
    if not PREDICTIONS.exists():
        return set()
    out = set()
    for line in PREDICTIONS.read_text().splitlines():
        rec = json.loads(line)
        if "error" not in rec:
            out.add((rec["id"], rec["reader"]))
    return out


def run(readers: list[str]) -> None:
    items = json.loads(MANIFEST.read_text())["items"]
    done = _done()
    # Reader by reader: each model loads once and stays warm.
    for key in readers:
        todo = [it for it in items if (it["id"], key) not in done]
        if not todo:
            continue
        fn = _reader_fn(key)
        print(f"{READERS[key]}: {len(todo)} crops")
        for i, it in enumerate(todo, 1):
            img = cv2.imread(str(ROOT / it["file"]), cv2.IMREAD_GRAYSCALE)
            t0 = time.perf_counter()
            rec = {"id": it["id"], "reader": key}
            try:
                rec["text"] = fn(img)
            except Exception as exc:  # recorded and retried on the next run
                rec["error"] = f"{type(exc).__name__}: {exc}"
            rec["seconds"] = round(time.perf_counter() - t0, 3)
            with PREDICTIONS.open("a") as f:
                f.write(json.dumps(rec, ensure_ascii=False) + "\n")
            if i % 25 == 0:
                print(f"  {i}/{len(todo)}", flush=True)


def _vocabulary(split: str) -> list[str]:
    """Every distinct (normalized) word in a full official split: the
    standard "full lexicon" setting for lexicon-based word recognition."""
    import pyarrow.parquet as pq

    words = pq.read_table(RAW / f"{split}.parquet", columns=["text"]).column("text").to_pylist()
    return sorted({w for w in map(normalize, words) if w})


def _snap(items: list[dict], vocab: list[str]) -> list[dict]:
    """Replace each reading by its nearest lexicon word (Levenshtein), the way
    the app snaps a drug name to its drug list. No threshold, so nothing tuned."""
    from rapidfuzz import process
    from rapidfuzz.distance import Levenshtein

    def snap(text):
        n = normalize(text)
        return process.extractOne(n, vocab, scorer=Levenshtein.distance)[0] if n else None
    return [{**it, "preds": {r: snap(t) for r, t in it["preds"].items()}} for it in items]


def _items(split: str, readers: list[str]) -> tuple[list[dict], list[str]]:
    manifest = json.loads(MANIFEST.read_text())["items"]
    preds: dict[tuple[str, str], dict] = {}
    for line in PREDICTIONS.read_text().splitlines():
        rec = json.loads(line)
        if "error" not in rec:
            preds[(rec["id"], rec["reader"])] = rec
    items, incomplete = [], []
    for it in manifest:
        if it["split"] != split:
            continue
        if any((it["id"], r) not in preds for r in readers):
            incomplete.append(it["id"])
            continue
        items.append({"id": it["id"], "truth": it["truth"],
                      "preds": {r: preds[(it["id"], r)]["text"] for r in readers},
                      "seconds": {r: preds[(it["id"], r)]["seconds"] for r in readers}})
    return items, incomplete


def score(readers: list[str]) -> None:
    dev_items, dev_missing = _items("dev", readers)
    test_items, test_missing = _items("test", readers)
    if dev_missing or test_missing:
        print(f"warning: {len(dev_missing)} dev and {len(test_missing)} test crops lack a reading and are left out")
    dev = score_items(dev_items, readers)
    best = max(readers, key=lambda r: (dev["readers"][r]["word_accuracy"]["rate"], -dev["readers"][r]["cer"]["mean"]))
    test = score_items(test_items, readers, best_reader=best)
    test["examples"] = test["examples"][:400]
    # Closed-vocabulary condition: each split is snapped to its own full vocabulary.
    dev_vocab, test_vocab = _vocabulary("validation"), _vocabulary("test")
    dev_lex = score_items(_snap(dev_items, dev_vocab), readers)
    best_lex = max(readers, key=lambda r: (dev_lex["readers"][r]["word_accuracy"]["rate"], -dev_lex["readers"][r]["cer"]["mean"]))
    test_lex = score_items(_snap(test_items, test_vocab), readers, best_reader=best_lex)
    test_lex["examples"] = test_lex["examples"][:400]
    result = {
        "dataset": {
            "name": "IIIT-INDIC-HW-WORDS (Hindi)",
            "citation": "S. Gongidi and C. V. Jawahar, \"IIIT-INDIC-HW-WORDS: A Dataset for Indic Handwritten "
                        "Text Recognition\", ICDAR 2021.",
            "url": "https://cvit.iiit.ac.in/research/projects/cvit-projects/iiit-indic-hw-words",
            "copy": "https://huggingface.co/datasets/c3rl/IIIT-INDIC-HW-WORDS-Hindi",
            "task": "Recognise one handwritten Hindi word per image; exact match after normalization.",
            "sample": {"seed": SEED, "dev": len(dev_items), "test": len(test_items),
                       "dev_split": "validation", "test_split": "test",
                       "test_split_size": 12869, "dev_split_size": 12708},
        },
        "readers": {r: READERS[r] for r in readers},
        "excluded": {"doctr": "docTR's recognizer has no Devanagari characters; it cannot score above 0."},
        "failed": {"dev": dev_missing, "test": test_missing,
                   "note": "MedGemma looped on these crops twice and returned no reading; they are left out for every reader."},
        "best_reader_on_dev": best,
        "dev_word_accuracy": {r: dev["readers"][r]["word_accuracy"]["rate"] for r in readers},
        "test": test,
        "lexicon": {"best_reader_on_dev": best_lex,
                    "dev_word_accuracy": {r: dev_lex["readers"][r]["word_accuracy"]["rate"] for r in readers},
                    "vocabulary": {"dev": len(dev_vocab), "test": len(test_vocab)},
                    "test": test_lex},
        "generated": date.today().isoformat(),
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=1))
    print(f"wrote {OUT.relative_to(ROOT)}  (best on dev: {best})")
    for r in readers:
        s = test["readers"][r]
        print(f"  {READERS[r]:<24} acc {s['word_accuracy']['rate']:.3f} {s['word_accuracy']['ci']}  "
              f"CER {s['cer']['mean']:.3f}  {s['median_seconds']}s")
    c = test["consensus"]
    print(f"  consensus  coverage {c['coverage']}  selective acc {c['selective_accuracy']['rate']} "
          f"{c['selective_accuracy']['ci']}")
    print(f"  lexicon: best on dev {best_lex}; " + ", ".join(
        f"{r} {test_lex['readers'][r]['word_accuracy']['rate']:.3f}" for r in readers)
        + f"; consensus coverage {test_lex['consensus']['coverage']} acc {test_lex['consensus']['selective_accuracy']['rate']}")
    if test["fallback"]:
        f = test["fallback"]
        print(f"  consensus+fallback acc {f['word_accuracy']['rate']} {f['word_accuracy']['ci']}  "
              f"McNemar p={f['mcnemar']['p']}")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("prepare")
    p.add_argument("--dev", type=int, default=100)
    p.add_argument("--test", type=int, default=400)
    r = sub.add_parser("run")
    r.add_argument("--readers", default=",".join(READERS))
    s = sub.add_parser("score")
    s.add_argument("--readers", default=",".join(READERS))
    args = ap.parse_args()
    if args.cmd == "prepare":
        prepare(args.dev, args.test)
    elif args.cmd == "run":
        run(args.readers.split(","))
    else:
        score(args.readers.split(","))


if __name__ == "__main__":
    main()
