"""Builds data/drug_lexicon.csv: the most common generic medicines in the
Indian product dataset, with their most common brand names as aliases.

Strengths are dropped on purpose: matching uses names only.
Devanagari spellings are added in a separate step.

Usage: python3 scripts/build_drug_lexicon.py [--top 300]
"""

from __future__ import annotations

import argparse
import re
from collections import Counter, defaultdict
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
SOURCE = ROOT / "data" / "raw" / "indian_medicine_data.csv"
OUT = ROOT / "data" / "drug_lexicon.csv"

_STRENGTH = re.compile(r"\(.*?\)|\d+(\.\d+)?\s*(mg|mcg|g|ml|iu|%|units?)(/\s*\d*\s*\w+)?", re.IGNORECASE)
_FORM_WORDS = re.compile(
    r"\b(tablets?|tabs?|capsules?|caps?|syrups?|susp(ension)?|injections?|inj|drops?|"
    r"cream|gel|ointment|lotion|powder|sachets?|infusion|solution|suspension|"
    r"oral|forte|dt|sr|xr|cr|mr|ds|ls|plus|duo)\b",
    re.IGNORECASE,
)


_SALT_WORDS = re.compile(
    r"\b(sodium|potassium|calcium|hydrochloride|hcl|maleate|besylate|mesylate|sulphate|sulfate|"
    r"acetate|citrate|tartrate|succinate|phosphate|bromide|dihydrate|monohydrate|anhydrous)\b",
    re.IGNORECASE,
)
_SPELLING = {
    "amoxycillin": "amoxicillin",
    "acetaminophen": "paracetamol",
    "thyroxine": "levothyroxine",
}
MIN_ALIAS_LENGTH = 4


def _normalize_generic(core: str) -> str:
    core = _SALT_WORDS.sub(" ", core)
    core = re.sub(r"\s+", " ", core).strip(" -,.")
    return _SPELLING.get(core, core)


def generic_names(composition: str) -> list[str]:
    """'Amoxycillin  (500mg)' + 'Clavulanic Acid (125mg)' -> ['amoxycillin', 'clavulanic acid']."""
    if not isinstance(composition, str):
        return []
    names = []
    for part in composition.split("+"):
        core = _STRENGTH.sub(" ", part)
        core = _normalize_generic(core.lower())
        if len(core) >= 3 and core.replace(" ", "").isalpha():
            names.append(core)
    return names


def brand_alias(name: str) -> str:
    core = _STRENGTH.sub(" ", str(name))
    core = _FORM_WORDS.sub(" ", core)
    core = re.sub(r"\s+", " ", core).strip(" -,.")
    return core


def build(top: int) -> pd.DataFrame:
    df = pd.read_csv(SOURCE)
    df = df[df["Is_discontinued"] == False]  # noqa: E712 (column is parsed as bool)
    product_count: Counter[str] = Counter()
    brands: dict[str, Counter[str]] = defaultdict(Counter)

    for name, c1, c2 in zip(df["name"], df["short_composition1"], df["short_composition2"]):
        generics = set(generic_names(c1)) | set(generic_names(c2))
        # Single-ingredient products define the drug; combinations are rarer and
        # would crowd the list with combination names.
        if len(generics) != 1:
            continue
        (generic,) = generics
        product_count[generic] += 1
        alias = brand_alias(name)
        if len(alias) >= MIN_ALIAS_LENGTH and alias.lower() != generic:
            brands[generic][alias] += 1

    rows = []
    for generic, count in product_count.most_common(top):
        aliases = [a for a, _ in brands[generic].most_common(5)]
        rows.append({
            "canonical": generic.title(),
            "aliases": "; ".join(aliases),
            "devanagari": "",
            "products": count,
        })
    return pd.DataFrame(rows)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--top", type=int, default=300)
    args = parser.parse_args()
    lexicon = build(args.top)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    lexicon.to_csv(OUT, index=False)
    print(f"wrote {len(lexicon)} drugs to {OUT}")


if __name__ == "__main__":
    main()
