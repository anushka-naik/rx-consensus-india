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
# Hand-maintained additions (generic synonyms such as Thyroxine, common
# brands, drugs outside the generated top-300). Kept separate so rebuilding
# drug_lexicon.csv does not drop them.
EXTRA_LEXICON_PATH = LEXICON_PATH.with_name("drug_lexicon_extra.csv")
MIN_SCORE = 85
# A match only *replaces* the name read from the page when it is this close
# (typo-level). Between MIN_SCORE and this it is a suggestion: look-alike
# drug names (Albuterol/"Albutol", Prednisone/Prednisolone) sit in that band,
# and silently swapping one drug for another is worse than no match.
REPLACE_SCORE = 92
# Devanagari spellings of the same drug vary more (पैरासिटामोल / पारासिटामोल).
REPLACE_SCORE_DEVANAGARI = 88
MIN_SCORE_DEVANAGARI = 80
MIN_MARGIN = 5
MAX_WINDOW = 3

_NOISE = {
    "mg", "mcg", "gm", "g", "ml", "iu", "tab", "tabs", "tablet", "tablets", "cap", "caps",
    "capsule", "capsules", "syrup", "inj", "injection", "drops", "bd", "od", "tds", "qid", "hs",
    "sos", "prn", "sr", "xr", "er", "od", "bid",
    "inhaler", "cream", "ointment", "gel", "spray", "suspension", "solution", "drop", "lotion",
    "गोली", "गोलियाँ", "कैप्सूल", "मिग्र", "मिग्रा", "मि", "ग्र", "बार", "दिन", "में", "रात",
    "सुबह", "शाम", "एमजी", "ग्रा", "मिली", "टैबलेट",
}
# Words, keeping Devanagari vowel signs. Short letter+digit tokens survive
# whole ("d3", "b12") so Vitamin D3 and Vitamin B12 stay different drugs;
# other digits (strengths) separate words.
_WORD = re.compile(r"\b[a-z]{1,2}\d{1,3}\b|[^\s.,;:()\[\]/\-\d€+&]+")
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
    entries: dict[tuple[str, str], _Entry] = {}
    for path in (LEXICON_PATH, EXTRA_LEXICON_PATH):
        if not path.exists():
            continue
        with path.open(encoding="utf-8", newline="") as f:
            for row in csv.DictReader(f):
                canonical = row["canonical"].strip()
                keys = [canonical, *(a.strip() for a in (row["aliases"] or "").split(";") if a.strip())]
                if (row["devanagari"] or "").strip():
                    keys.append(row["devanagari"].strip())
                for k in keys:
                    key = " ".join(_words(k)) or _fold(k)
                    entries[(key, canonical)] = _Entry(key, canonical)
    return tuple(entries.values())


def _words(text: str) -> list[str]:
    # "MET-foromin": a hyphen inside a word is handwriting, not a word break.
    joined = re.sub(r"(?<=[^\W\d_])-(?=[^\W\d_])", "", _fold(text))
    return [w for w in _WORD.findall(joined) if w not in _NOISE and len(w) > 1]


def _windows(name: str) -> list[str]:
    words = _words(name)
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
    words = _words(name)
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
    """Returns (fields with confidently matched medication names replaced by
    the canonical name, one annotation per medication; weaker matches are
    annotated with applied=False and the name is left as read). Annotations are kept outside the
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
        applied = bool(match and match.score >= (
            REPLACE_SCORE_DEVANAGARI if _is_devanagari(match.matched_on) else REPLACE_SCORE))
        annotations.append({
            "read_as": med["name"],
            "matched": match.canonical if match else None,
            "score": round(match.score, 1) if match else None,
            "applied": applied,
        })
        updated.append({**med, "name": match.canonical} if applied else med)
    return {**fields, "medications": updated}, annotations


def confident_drug(name: str) -> str | None:
    """The lexicon drug for a name when the match is close enough to replace
    it (typo-level); None otherwise. Used to group readers' medications."""
    match = match_drug(name) if isinstance(name, str) else None
    if match is None:
        return None
    threshold = REPLACE_SCORE_DEVANAGARI if _is_devanagari(match.matched_on) else REPLACE_SCORE
    return match.canonical if match.score >= threshold else None


@lru_cache(maxsize=1)
def canonical_names() -> frozenset[str]:
    return frozenset(e.canonical for e in _entries())
