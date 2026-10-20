"""Snaps extracted medication names to the drug lexicon (data/drug_lexicon.csv).

A reader's medication name (for example "Metformin 500mg BD", or a Devanagari
spelling, or a misspelling) is compared against every canonical name, alias
and Devanagari spelling. The best-scoring sub-phrase wins if it is close
enough and clearly better than the best match for any other drug. Otherwise
the name is left as read and marked unmatched, rather than guessed.
"""

from __future__ import annotations

import csv
import re
import unicodedata
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from rapidfuzz import fuzz

LEXICON_PATH = Path(__file__).resolve().parents[2] / "data" / "drug_lexicon.csv"
MIN_SCORE = 85
MIN_SCORE_DEVANAGARI = 80
MIN_MARGIN = 5
MAX_WINDOW = 3

_NOISE = {
    "mg", "mcg", "gm", "g", "ml", "iu", "tab", "tabs", "tablet", "tablets", "cap", "caps",
    "capsule", "capsules", "syrup", "inj", "injection", "drops", "bd", "od", "tds", "qid", "hs",
    "sos", "prn", "sr", "xr", "er", "od", "bid",
    "गोली", "गोलियाँ", "कैप्सूल", "मिग्र", "मिग्रा", "मि", "ग्र", "बार", "दिन", "में", "रात",
    "सुबह", "शाम", "एमजी",
}
_WORD = re.compile(r"[^\s.,;:()\[\]/\-\d€]+")  # keeps Devanagari vowel signs
MIN_FUZZY_LENGTH = 6
_STRIP_MARKS = re.compile("[़‌‍]")  # nukta, ZWNJ, ZWJ


def _fold(text: str) -> str:
    text = unicodedata.normalize("NFC", text).lower()
    return _STRIP_MARKS.sub("", text).strip()


@dataclass(frozen=True)
class Match:
    canonical: str
    matched_on: str
    score: float


@dataclass(frozen=True)
class _Entry:
    key: str
    canonical: str


@lru_cache(maxsize=1)
def _entries() -> tuple[_Entry, ...]:
    entries = []
    with LEXICON_PATH.open(encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f):
            canonical = row["canonical"].strip()
            keys = [canonical, *(a.strip() for a in row["aliases"].split(";") if a.strip())]
            if row["devanagari"].strip():
                keys.append(row["devanagari"].strip())
            entries.extend(_Entry(_fold(k), canonical) for k in keys if k)
    return tuple(entries)


def _windows(name: str) -> list[str]:
    words = [w for w in _WORD.findall(_fold(name)) if w not in _NOISE and len(w) > 1]
    phrases = []
    for size in range(1, MAX_WINDOW + 1):
        for i in range(len(words) - size + 1):
            phrases.append(" ".join(words[i:i + size]))
    return phrases


def _is_devanagari(text: str) -> bool:
    return any("\u0900" <= ch <= "\u097f" for ch in text)


def match_drug(name: str) -> Match | None:
    """Returns the lexicon drug for a medication name, or None if unmatched.

    Candidates are sub-phrases of the name. Each is weighted by how much of the
    whole name it covers, so a single word ("सेटिरिजिन") cannot outrank the full
    name it is part of."""
    if not isinstance(name, str) or not name.strip():
        return None
    words = [w for w in _WORD.findall(_fold(name)) if w not in _NOISE and len(w) > 1]
    whole = len(" ".join(words))
    if whole == 0:
        return None
    best: dict[str, tuple[float, float, str]] = {}  # canonical -> (weighted, raw, phrase)
    for phrase in _windows(name):
        coverage = len(phrase) / whole
        for entry in _entries():
            if min(len(phrase), len(entry.key)) < MIN_FUZZY_LENGTH and phrase != entry.key:
                continue
            raw = fuzz.ratio(phrase, entry.key)
            weighted = raw * coverage
            if weighted > best.get(entry.canonical, (0.0, 0.0, ""))[0]:
                best[entry.canonical] = (weighted, raw, phrase)
    if not best:
        return None
    ranked = sorted(best.items(), key=lambda kv: kv[1][0], reverse=True)
    top_canonical, (top_weighted, top_raw, phrase) = ranked[0]
    threshold = MIN_SCORE_DEVANAGARI if _is_devanagari(phrase) else MIN_SCORE
    if top_raw < threshold:
        return None
    if len(ranked) > 1 and top_weighted - ranked[1][1][0] < MIN_MARGIN:
        return None
    return Match(canonical=top_canonical, matched_on=phrase, score=top_raw)


def apply_lexicon(fields: dict) -> tuple[dict, list[dict]]:
    """Returns (fields with matched medication names replaced by the canonical
    name, one annotation per medication). Annotations are kept outside the
    fields so template validation is unaffected."""
    medications = fields.get("medications")
    if not isinstance(medications, list):
        return fields, []
    annotations = []
    updated = []
    for med in medications:
        if not isinstance(med, dict) or not isinstance(med.get("name"), str):
            updated.append(med)
            continue
        match = match_drug(med["name"])
        annotations.append({
            "read_as": med["name"],
            "matched": match.canonical if match else None,
            "score": round(match.score, 1) if match else None,
        })
        updated.append({**med, "name": match.canonical} if match else med)
    return {**fields, "medications": updated}, annotations
