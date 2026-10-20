"""Fills the `devanagari` column of data/drug_lexicon.csv.

Asks local MedGemma (via Ollama) for the Devanagari spelling each medicine
name is commonly written with on Hindi prescriptions, in batches. A spelling
is kept only if it is valid Devanagari; everything else stays blank and is
reported, so nothing unverified enters the lexicon silently.

Every generated entry records `devanagari_source` = "medgemma". Treat each
spelling as a candidate to review, not a fact.

Usage:
  python3 scripts/add_devanagari_spellings.py [--batch 20]
  python3 scripts/add_devanagari_spellings.py --retry-missing [--batch 10]
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from pipeline.ollama_client import chat  # noqa: E402

LEXICON = Path(__file__).resolve().parent.parent / "data" / "drug_lexicon.csv"
MODEL = "medgemma:latest"

DEVANAGARI_ONLY = re.compile("^[ऀ-ॿ०-९ ]+$")
# Two vowel signs or viramas in a row are not valid Devanagari spelling.
BROKEN_MARKS = re.compile("[ा-्][ा-्]")

PROMPT = """You are helping build a list of medicine names as they are commonly \
written by Hindi-speaking doctors and pharmacists in Devanagari script.

For each generic medicine name below, give the Devanagari spelling most \
commonly used in Hindi prescriptions (phonetic spelling of the English name). \
Reply with only a JSON object mapping each input name to its Devanagari spelling. \
Use no Latin letters, no strengths, no explanations.

Names:
{names}"""


def is_valid_spelling(spelling: str) -> bool:
    return bool(DEVANAGARI_ONLY.match(spelling)) and not BROKEN_MARKS.search(spelling)


def ask(names: list[str]) -> dict[str, str]:
    response = chat(
        {
            "model": MODEL,
            "stream": False,
            "format": "json",
            "messages": [{"role": "user", "content": PROMPT.format(names="\n".join(names))}],
        },
        timeout=300,
    )
    try:
        mapping = json.loads(response["message"]["content"])
    except json.JSONDecodeError:
        return {}
    if not isinstance(mapping, dict):
        return {}
    return {k: v for k, v in mapping.items() if isinstance(v, str)}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--batch", type=int, default=20)
    parser.add_argument("--retry-missing", action="store_true",
                        help="only regenerate blank or invalid entries")
    args = parser.parse_args()

    lexicon = pd.read_csv(LEXICON, keep_default_na=False)
    existing = dict(zip(lexicon["canonical"], lexicon["devanagari"]))
    spellings = {k: v for k, v in existing.items() if is_valid_spelling(v)}

    todo = [n for n in lexicon["canonical"] if n not in spellings] if args.retry_missing else list(lexicon["canonical"])
    if not args.retry_missing:
        spellings = {}

    for start in range(0, len(todo), args.batch):
        batch = todo[start:start + args.batch]
        for name, spelling in ask(batch).items():
            spelling = spelling.strip()
            if name in batch and is_valid_spelling(spelling):
                spellings[name] = spelling
        print(f"{min(start + args.batch, len(todo))}/{len(todo)} processed", flush=True)

    lexicon["devanagari"] = lexicon["canonical"].map(lambda n: spellings.get(n, ""))
    lexicon["devanagari_source"] = lexicon["devanagari"].map(lambda s: "medgemma" if s else "")
    lexicon.to_csv(LEXICON, index=False)
    print(f"Valid Devanagari spellings: {len(spellings)}/{len(lexicon)}. Blank: {len(lexicon) - len(spellings)}")


if __name__ == "__main__":
    main()
