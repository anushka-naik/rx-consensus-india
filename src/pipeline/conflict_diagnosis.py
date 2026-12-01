"""Explains why a field disagrees across readers, in plain categories.

Each comparison row from agreement.py gets one cause. Causes are checked in
order, so the most specific explanation wins. The rules only use what the
readers produced, so every label can be traced to the values it came from.
"""

from __future__ import annotations

import re
from collections import Counter
from difflib import SequenceMatcher

from pipeline.drug_lexicon import match_drug

CAUSES = {
    "translation_changed": (
        "Translation changed it",
        "The readers agreed before translation, then differed after it.",
    ),
    "unrecognized_drug": (
        "Not a known drug",
        "At least one reader wrote a medicine name that is not in the drug lexicon.",
    ),
    "missed_by_readers": (
        "Only one reader found it",
        "Some readers returned nothing for this field, so the rest is a single reading.",
    ),
    "numbers_differ": (
        "Numbers read differently",
        "The readers agree on the words but disagree on a number, such as a dose or a reading.",
    ),
    "script_differs": (
        "Mixed scripts",
        "One reader wrote in Devanagari and another in Latin letters, so they cannot be compared directly.",
    ),
    "spelling_differs": (
        "Spelling differs slightly",
        "The readings look like the same word with a small spelling difference.",
    ),
    "different_reading": (
        "Different words read",
        "The readers produced clearly different text for this field.",
    ),
}

_DIGITS = re.compile(r"\d+")
_WORDS = re.compile(r"[\d\W_]+")


def _is_devanagari(text: str) -> bool:
    return any("ऀ" <= ch <= "ॿ" for ch in text)


def _similarity(a: str, b: str) -> float:
    return SequenceMatcher(None, a.lower(), b.lower()).ratio()


def _same_words(values: list[str]) -> bool:
    """True when the readings differ only in their digits."""
    letters = [_WORDS.sub("", v).strip() for v in values]
    return min(_similarity(a, b) for a in letters for b in letters) >= 0.8


def _is_drug_name_row(field: str) -> bool:
    """medications[X] holds a drug name; medications[X].dose / .frequency do not."""
    return field.startswith("medications[") and field.endswith("]")


def diagnose(row: dict, before: dict | None = None) -> dict:
    values = {src: v for src, v in row["values"].items() if v is not None}
    present = list(values.values())
    cause, detail, outlier = "different_reading", "", None

    if before and before.get("level") in ("agree", "majority") and row["level"] == "conflict":
        cause = "translation_changed"
        detail = "Before translation these readers matched; translation separated them."
    elif _is_drug_name_row(row["field"]) and any(match_drug(v) is None for v in present):
        cause = "unrecognized_drug"
        bad = [src for src, v in values.items() if match_drug(v) is None]
        outlier = bad[0] if bad else None
        detail = f"Not matched to the lexicon: {', '.join(repr(values[s]) for s in bad)}."
    elif len(present) == 1 and row["n"] > 1:
        cause = "missed_by_readers"
        (only,) = [s for s in values]
        outlier = only
        detail = f"Only the {only} reader returned a value."
    elif len(present) >= 2 and len({tuple(_DIGITS.findall(v)) for v in present}) > 1 and _same_words(present):
        cause = "numbers_differ"
    elif len(present) >= 2 and len({_is_devanagari(v) for v in present}) > 1:
        cause = "script_differs"
    elif len(present) >= 2 and min(_similarity(a, b) for a in present for b in present) >= 0.6:
        cause = "spelling_differs"

    label, explanation = CAUSES[cause]
    return {"cause": cause, "label": label, "explanation": explanation, "detail": detail, "outlier": outlier}


def summarize(rows: list[dict]) -> dict:
    causes = Counter(r["diagnosis"]["cause"] for r in rows if r["level"] != "agree")
    return {cause: causes.get(cause, 0) for cause in CAUSES if causes.get(cause, 0)}
