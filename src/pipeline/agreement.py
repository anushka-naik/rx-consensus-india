"""Field-level agreement across several MedGemma extractions of the same
page -- an early, small-N preview of S2's vote-entropy confidence idea.

With only 2-3 extraction paths (docTR text, EasyOCR text, direct image)
this is not the real S2 arbitration (no token alignment, no weighted
voting, no lexicon correction). It compares the *extracted fields*:
each source casts one vote per field -- for a value, or for "absent" --
and per-field vote entropy is reported alongside a simple
agree / majority / conflict level.

Values are compared after normalization (case, punctuation,
whitespace -- script-agnostic, so Devanagari is compared, not erased)
plus a fuzzy-match tolerance for OCR-style misspellings, except that
any difference in the digits present counts as a real disagreement
("100 mg" vs "1000 mg" is not a typo). Medication names are matched on
their core drug name ("Tab. Paracetamol 650 mg" ~ "Paracetamol").
Values in different scripts (e.g. "Ramesh" vs "रमेश") never match --
that would need transliteration.
"""

from __future__ import annotations

import math
import re
import unicodedata
from collections import Counter

from rapidfuzz import fuzz

FUZZY_THRESHOLD = 85
_ABSENT = None


_DOSAGE_FORM = re.compile(
    r"^\s*(tab|tabs|tablet|cap|caps|capsule|syr|syrup|inj|injection|susp|oint|drops?)\b\.?\s*",
    re.IGNORECASE,
)


def _norm(value: str) -> str:
    # Keep letters, digits and combining marks (Devanagari vowel signs
    # are category M) in any script; everything else separates words.
    kept = "".join(
        ch if unicodedata.category(ch)[0] in "LNM" else " " for ch in value.lower()
    )
    return " ".join(kept.split())


def _drug_key(name: str) -> str:
    """Core drug name for matching: drops a leading dosage form and
    everything from the first digit (strength, then often sig text)."""
    core = _DOSAGE_FORM.sub("", name)
    core = re.split(r"\d", core, maxsplit=1)[0].strip(" .,-:")
    return core or name


# Words that describe a condition or a reading without naming it, so
# "Penicillin allergy" and "Allergy to penicillin" name the same thing.
_GENERIC_WORDS = {
    "a", "an", "the", "of", "to", "for", "with", "and", "or", "in", "on", "at", "by", "is",
    "allergy", "allergic", "reaction", "temperature", "temp", "blood", "pressure", "mmhg", "bpm",
}


def _same(a: str, b: str) -> bool:
    na, nb = _norm(a), _norm(b)
    if na == nb:
        return True
    if re.findall(r"\d+", na) != re.findall(r"\d+", nb):
        return False
    return fuzz.ratio(na, nb) >= FUZZY_THRESHOLD


def _content_words(value: str) -> set[str]:
    return {w for w in _norm(value).split() if w not in _GENERIC_WORDS}


def _same_content(a: str, b: str) -> bool:
    """Same item if it is the same, or if one names a subset of the other's
    content words (with the subset containing a real word, not just a number)."""
    if _same(a, b):
        return True
    wa, wb = _content_words(a), _content_words(b)
    small, large = (wa, wb) if len(wa) <= len(wb) else (wb, wa)
    if not small or not small <= large:
        return False
    return small == large or any(len(w) >= 3 and not w.isdigit() for w in small)


def _as_str(value) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _as_dict(value) -> dict:
    return value if isinstance(value, dict) else {}


def _as_str_list(value) -> list[str]:
    if isinstance(value, str):
        value = [value]
    if not isinstance(value, list):
        return []
    return [s for s in (_as_str(v) for v in value if not isinstance(v, (dict, list))) if s]


def _as_med_list(value) -> list[dict]:
    if not isinstance(value, list):
        return []
    meds = []
    for item in value:
        if isinstance(item, str):
            item = {"name": item}
        if isinstance(item, dict) and _as_str(item.get("name")):
            meds.append(item)
    return meds


class _Clusters:
    """Groups strings that name the same item; each cluster is represented by
    its most common original spelling (first seen wins ties)."""

    def __init__(self) -> None:
        self._members: list[list[str]] = []

    def add(self, value: str) -> int:
        for i, members in enumerate(self._members):
            if _same_content(members[0], value):
                members.append(value)
                return i
        self._members.append([value])
        return len(self._members) - 1

    def find(self, value: str) -> int | None:
        for i, members in enumerate(self._members):
            if _same_content(members[0], value):
                return i
        return None

    def representative(self, i: int) -> str:
        return Counter(self._members[i]).most_common(1)[0][0]

    def __len__(self) -> int:
        return len(self._members)


def _vote_row(
    field: str, values: dict[str, str | None], keys: dict[str, str] | None = None
) -> dict | None:
    """One comparison row: every source in `values` votes for its value's
    cluster, or for absent (None). `keys` optionally overrides what each
    source's value is compared by (display still uses `values`)."""
    if all(v is None for v in values.values()):
        return None
    keys = keys or {}
    clusters = _Clusters()
    votes: dict[str, int | None] = {
        src: (clusters.add(keys.get(src, v)) if v is not None else _ABSENT)
        for src, v in values.items()
    }
    n = len(values)
    counts = Counter(votes.values())
    top_cluster, support = max(
        ((c, k) for c, k in counts.items() if c is not _ABSENT), key=lambda ck: ck[1]
    )
    if support == n:
        level = "agree"
    elif support > n / 2:
        level = "majority"
    else:
        level = "conflict"
    entropy = -sum((k / n) * math.log(k / n) for k in counts.values())
    has_consensus = support > n / 2
    return {
        "field": field,
        "values": dict(values),
        "in_consensus": {src: has_consensus and c == top_cluster for src, c in votes.items()},
        "consensus": clusters.representative(top_cluster) if has_consensus else None,
        "support": support,
        "n": n,
        "level": level,
        "entropy": abs(round(entropy / math.log(n), 3)) if n > 1 else 0.0,
    }


def _age_key(value: str) -> str:
    """Age is a number: "45", "45 years", "45 वर्ष" all compare as "45"."""
    digits = re.findall(r"\d+", value)
    return " ".join(digits) if digits else value


def _scalar_rows(sources: dict[str, dict], group: str, keys: list[str]) -> list[dict]:
    rows = []
    for key in keys:
        values = {src: _as_str(_as_dict(f.get(group)).get(key)) for src, f in sources.items()}
        compare_by = (
            {src: _age_key(v) for src, v in values.items() if v}
            if (group, key) == ("patient", "age")
            else None
        )
        row = _vote_row(f"{group}.{key}", values, keys=compare_by)
        if row:
            rows.append(row)
    return rows


def _condition_key(name: str) -> str:
    """Core diagnosis name: drops an English gloss in parentheses and a
    leading "Type N" qualifier, so "Hypertension (High Blood Pressure)" ~
    "Hypertension" and "Type 2 Diabetes" ~ "Diabetes"."""
    core = re.sub(r"\(.*?\)", " ", name)
    core = re.sub(r"^\s*type\s*\d+\s+", "", core, flags=re.IGNORECASE)
    return core.strip(" .,-:") or name


def _list_rows(field: str, per_source: dict[str, list[str]], key=None) -> list[dict]:
    key = key or (lambda item: item)
    clusters = _Clusters()
    for items in per_source.values():
        for item in items:
            clusters.add(key(item))
    rows = []
    for i in range(len(clusters)):
        label = clusters.representative(i)
        matched = {
            src: next((item for item in items if clusters.find(key(item)) == i), None)
            for src, items in per_source.items()
        }
        rows.append(_vote_row(
            f"{field}[{label}]",
            matched,
            keys={src: key(item) for src, item in matched.items() if item is not None},
        ))
    return rows


def _medication_rows(sources: dict[str, dict]) -> list[dict]:
    meds = {src: _as_med_list(f.get("medications")) for src, f in sources.items()}
    rows = []
    clusters = _Clusters()
    for ms in meds.values():
        for m in ms:
            clusters.add(_drug_key(_as_str(m["name"])))
    for i in range(len(clusters)):
        label = clusters.representative(i)
        matched = {
            src: next(
                (m for m in meds[src] if clusters.find(_drug_key(_as_str(m["name"]))) == i), None
            )
            for src in sources
        }
        rows.append(
            _vote_row(
                f"medications[{label}]",
                {src: _as_str(m["name"]) if m else None for src, m in matched.items()},
                keys={src: _drug_key(_as_str(m["name"])) for src, m in matched.items() if m},
            )
        )
        # Dose/frequency are only compared among sources that found the
        # drug at all -- otherwise a missed drug is penalized twice.
        present = {src: m for src, m in matched.items() if m is not None}
        if len(present) >= 2:
            for attr in ("dose", "frequency"):
                row = _vote_row(
                    f"medications[{label}].{attr}",
                    {src: _as_str(m.get(attr)) for src, m in present.items()},
                )
                if row:
                    rows.append(row)
    return rows


def compare_extractions(extractions: dict[str, dict | None]) -> dict:
    """Compares extracted-field dicts keyed by source id. Sources whose
    output is missing or an error dict are excluded (and reported)."""
    sources: dict[str, dict] = {}
    excluded: dict[str, str] = {}
    for src, fields in extractions.items():
        if not isinstance(fields, dict):
            excluded[src] = "no output"
        elif "error" in fields:
            excluded[src] = str(fields["error"])
        else:
            sources[src] = fields

    result: dict = {"sources": list(sources), "excluded": excluded, "rows": []}
    if len(sources) < 2:
        result["note"] = "Agreement needs at least two successful extractions."
        result["summary"] = {"agree": 0, "majority": 0, "conflict": 0, "agreement_rate": None}
        return result

    rows = [
        *_scalar_rows(sources, "patient", ["name", "age"]),
        *_list_rows("conditions", {s: _as_str_list(f.get("conditions")) for s, f in sources.items()},
                    key=_condition_key),
        *_medication_rows(sources),
        *_scalar_rows(sources, "vitals", ["bp", "pulse"]),
        *_list_rows(
            "vitals.other",
            {s: _as_str_list(_as_dict(f.get("vitals")).get("other")) for s, f in sources.items()},
        ),
        *_list_rows("allergies", {s: _as_str_list(f.get("allergies")) for s, f in sources.items()}),
    ]
    result["rows"] = rows
    levels = Counter(r["level"] for r in rows)
    result["summary"] = {
        "agree": levels["agree"],
        "majority": levels["majority"],
        "conflict": levels["conflict"],
        "agreement_rate": round(levels["agree"] / len(rows), 3) if rows else None,
    }
    return result


def compare_template_extractions(extractions: dict[str, dict | None]) -> dict:
    """Compare arbitrary template leaf paths. Custom arrays align by index.

    The clinical default keeps its drug-name alignment in compare_extractions;
    arbitrary list items have no universal semantic identifier.
    """
    sources = {src: fields for src, fields in extractions.items()
               if isinstance(fields, dict) and "error" not in fields}
    excluded = {src: str(fields.get("error")) if isinstance(fields, dict) else "no output"
                for src, fields in extractions.items() if src not in sources}
    result = {"sources": list(sources), "excluded": excluded, "rows": [],
              "note": "Custom-template list items are compared by position."}
    if len(sources) < 2:
        result["note"] = "Agreement needs at least two successful extractions."
        result["summary"] = {"agree": 0, "majority": 0, "conflict": 0, "agreement_rate": None}
        return result

    def flatten(value, path=""):
        if isinstance(value, dict):
            return {key: leaf for k, v in value.items()
                    for key, leaf in flatten(v, f"{path}.{k}" if path else k).items()}
        if isinstance(value, list):
            return {key: leaf for i, v in enumerate(value)
                    for key, leaf in flatten(v, f"{path}[{i}]").items()}
        return {path: _as_str(value)}

    flattened = {src: flatten(fields) for src, fields in sources.items()}
    keys = dict.fromkeys(key for fields in flattened.values() for key in fields)
    result["rows"] = [row for key in keys
                      if (row := _vote_row(key, {src: values.get(key) for src, values in flattened.items()}))]
    levels = Counter(row["level"] for row in result["rows"])
    result["summary"] = {
        "agree": levels["agree"], "majority": levels["majority"], "conflict": levels["conflict"],
        "agreement_rate": round(levels["agree"] / len(result["rows"]), 3) if result["rows"] else None,
    }
    return result
