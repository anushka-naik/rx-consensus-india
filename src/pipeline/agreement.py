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

from pipeline.drug_lexicon import canonical_names, confident_drug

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
    # Cut at the strength ("Paracetamol 650 mg"), but not at a digit that is
    # part of the name ("Vitamin D3", "Vitamin B12").
    core = re.split(r"(?<![A-Za-z0-9])\d", core, maxsplit=1)[0].strip(" .,-:")
    return core or name


# Words that describe a condition or a reading without naming it, so
# "Penicillin allergy" and "Allergy to penicillin" name the same thing.
_GENERIC_WORDS = {
    "a", "an", "the", "of", "to", "for", "with", "and", "or", "in", "on", "at", "by", "is",
    "allergy", "allergic", "reaction", "temperature", "temp", "blood", "pressure", "mmhg", "bpm",
    # Too general to identify an allergy: "allergy to drugs" must not absorb
    # "sulfa drug allergy" and drop the word that matters.
    "drug", "drugs", "medicine", "medicines", "medication", "medications",
}


# Units that change a quantity's meaning: "50 mg" and "50 mcg" differ
# 1000-fold, however similar the strings look.
_UNITS = {
    "mg": "mg", "milligram": "mg", "milligrams": "mg",
    "mcg": "mcg", "µg": "mcg", "μg": "mcg", "ug": "mcg", "microgram": "mcg", "micrograms": "mcg",
    "g": "g", "gm": "g", "gram": "g", "grams": "g",
    "ml": "ml", "l": "l",
    "iu": "iu", "unit": "iu", "units": "iu", "u": "iu",
    "%": "%",
}
_UNIT_TOKEN = re.compile(r"(?<=\d)\s*(µg|μg|%|[a-z]+)", re.IGNORECASE)


def _units(value: str) -> list[str]:
    return [_UNITS[u.lower()] for u in _UNIT_TOKEN.findall(value) if u.lower() in _UNITS]


def _same(a: str, b: str) -> bool:
    a, b = fix_ocr_digits(a), fix_ocr_digits(b)
    na, nb = _norm(a), _norm(b)
    if na == nb:
        return True
    if re.findall(r"\d+", na) != re.findall(r"\d+", nb):
        return False
    ua, ub = _units(a), _units(b)
    if bool(ua) != bool(ub) and _norm(_UNIT_TOKEN.sub(" ", a)) == _norm(_UNIT_TOKEN.sub(" ", b)):
        return True  # "500" and "500 mg": the unit was left off, not contradicted
    if ua and ub:
        if ua != ub:
            return False
        # Same quantities in the same units: compare whatever else is written.
        ra, rb = (_norm(_UNIT_TOKEN.sub(" ", v)) for v in (a, b))
        return ra == rb or fuzz.ratio(ra, rb) >= FUZZY_THRESHOLD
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


# Models sometimes write "no value" as text; that is an absent vote.
_NULL_TEXT = {"null", "none", "n/a", "na", "nil", "-", "--", "not available", "not mentioned", "unknown"}


def _as_str(value) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return None if not text or text.lower() in _NULL_TEXT else text


def fix_ocr_digits(value: str) -> str:
    """Letter O read for a zero inside a number ("50O MG" -> "500 MG")."""
    return re.sub(r"(?<=\d)[oO](?=[\doO]|\s|$|[a-zA-Z]{1,3}\b)", "0", re.sub(r"(?<=\d)[oO](?=[oO]*\d)", "0", value))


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

    def __init__(self, same=None) -> None:
        self._members: list[list[str]] = []
        self._same = same or _same_content

    def add(self, value: str) -> int:
        for i, members in enumerate(self._members):
            if self._same(members[0], value):
                members.append(value)
                return i
        self._members.append([value])
        return len(self._members) - 1

    def find(self, value: str) -> int | None:
        for i, members in enumerate(self._members):
            if self._same(members[0], value):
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
    # A key of None means "said something, but nothing this field votes on"
    # (a frequency field holding only "1 tablet"): an absent vote, shown as written.
    votes: dict[str, int | None] = {
        src: (_ABSENT if v is None or (src in keys and keys[src] is None) else clusters.add(keys.get(src, v)))
        for src, v in values.items()
    }
    if all(c is _ABSENT for c in votes.values()):
        return None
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

    def shown(cluster: int) -> str:
        # Show what readers actually wrote ("twice a day"), not the key they
        # were compared by ("2/day"): the most common original reading.
        written = [values[src] for src, c in votes.items() if c == cluster]
        return Counter(written).most_common(1)[0][0]

    return {
        "field": field,
        "values": dict(values),
        # The vote itself, so the result can be checked: which sources fell
        # into which cluster, and which voted "absent".
        "clusters": [
            {"value": shown(i),
             "sources": [src for src, c in votes.items() if c == i]}
            for i in range(len(clusters))
        ],
        "absent": [src for src, c in votes.items() if c is _ABSENT],
        "in_consensus": {src: has_consensus and c == top_cluster for src, c in votes.items()},
        "consensus": shown(top_cluster) if has_consensus else None,
        # Ablation, not the decision rule: majority among readers that gave
        # a value, needing at least two in agreement.
        "present_consensus": shown(top_cluster)
        if support >= 2 and support > (n - counts.get(_ABSENT, 0)) / 2 else None,
        "support": support,
        "n": n,
        "level": level,
        "entropy": abs(round(entropy / math.log(n), 3)) if n > 1 else 0.0,
    }


# Checked first: "once a week" must never read as "once" (a day). Daily
# Methotrexate in place of weekly is a known fatal error.
_PER_WEEK = re.compile(r"\b(week|weekly|weeks)\b|सप्ताह|हफ्ते|हफ़्ते")
_TIMES_PER_DAY = [
    (re.compile(r"\b(sos|prn|as needed|when needed|when required|if needed|as required|if required"
                r"|when there is|in case of|if there is|on pain|for pain|if pain|when in pain)\b"), "as needed"),
    (re.compile(r"\b(qid|qds|four times)\b"), "4/day"),
    (re.compile(r"\b(tds|tid|thrice|three times)\b"), "3/day"),
    (re.compile(r"\b(bd|bid|twice|two times|2 times)\b"), "2/day"),
    (re.compile(r"\b(od|once|one time|1 time|daily|every day|once a day)\b"), "1/day"),
]
_TIMES_OF_DAY = [
    ("morning", re.compile(r"\b(morning|breakfast)\b")),
    ("afternoon", re.compile(r"\b(afternoon|noon|lunch)\b")),
    ("evening", re.compile(r"\bevening\b")),
    ("night", re.compile(r"\b(night|bedtime|bed time|hs|dinner)\b")),
]
_DOSING_PATTERN = re.compile(r"^\s*([01](?:\s*-\s*[01]){2,3})\b")  # 1-0-1, 1-1-1-1


_QUANTITY_ONLY = re.compile(
    r"^\s*(?:[\dIl½]+(?:\s*/\s*\d+)?|half|one|two)?\s*"
    r"(?:tablets?|tabs?|capsules?|caps?|tsp|teaspoons?|ml|drops?|puffs?|units?|sachets?)?\s*"
    r"(?:\(?\s*(?:after|before|with)\s+(?:meals?|food|breakfast|lunch|dinner)\s*\)?)?\s*\.?\s*$",
    re.IGNORECASE,
)


def frequency_vote_key(value: str) -> str | None:
    """What a frequency field votes for; None when it only states a quantity
    or meal timing ("1 tablet", "1 TABLET after food"), which says nothing
    about how often."""
    key = _frequency_key(value)
    if key == value and _QUANTITY_ONLY.match(value):
        return None
    return key


def _frequency_key(value: str) -> str:
    """How often, as a comparable key: "BD", "1-0-1" and "Twice a day
    (after meals)" all mean 2/day. Unrecognized wording is compared as is."""
    text = value.lower()
    m = _DOSING_PATTERN.match(text)
    if m:
        return f"{sum(int(x) for x in re.findall(r'[01]', m.group(1)))}/day"
    if _PER_WEEK.search(text):
        n = re.search(r"\b(\d+|once|twice|thrice)\b", text)
        count = {"once": "1", "twice": "2", "thrice": "3"}.get(n.group(1), n.group(1)) if n else "1"
        return f"{count}/week"
    for pattern, key in _TIMES_PER_DAY:
        if pattern.search(text):
            return key
    # "morning on an empty stomach" = 1/day; "morning and night" = 2/day.
    times = {t for t, p in _TIMES_OF_DAY if p.search(text)}
    if times:
        return f"{len(times)}/day"
    return value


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


_ALLERGEN_SYNONYMS = [
    (re.compile(r"\b(sul(?:f|ph)onamides?|sul(?:f|ph)a)\b", re.IGNORECASE), "sulfa"),
    (re.compile(r"\b(penicillins?|amoxy?cillin)\b", re.IGNORECASE), "penicillin"),
    (re.compile(r"\b(nsaids?|non-steroidal anti-inflammatory drugs?)\b", re.IGNORECASE), "nsaid"),
]


def _allergy_key(value: str) -> str:
    """"Sulfonamide drugs" and "Allergy to sulfa drugs" name the same allergy.
    ("Sulfur" is a different substance and is deliberately not merged.)
    Words that are already the canonical name are left as written."""
    for pattern, canonical in _ALLERGEN_SYNONYMS:
        value = pattern.sub(lambda m: m.group(0) if m.group(0).lower() == canonical else canonical, value)
    return value


_VITAL_KINDS = [
    ("temperature", re.compile(r"temp|°\s*[fc]\b|\bfever\b|तापमान", re.IGNORECASE)),
    ("spo2", re.compile(r"spo\s*2|sp\s*o2|saturation|oxygen", re.IGNORECASE)),
    ("weight", re.compile(r"weight|\bkg\b|वजन", re.IGNORECASE)),
    ("height", re.compile(r"height|\bcm\b", re.IGNORECASE)),
    ("sugar", re.compile(r"\brbs\b|\bfbs\b|ppbs|sugar|glucose|mg/dl", re.IGNORECASE)),
    ("respiration", re.compile(r"resp|\brr\b", re.IGNORECASE)),
]
_MEASURE = re.compile(r"(?<![A-Za-z])\d+(?:\.\d+)?")


def _vital_key(value: str) -> str:
    """"Temperature: 100.2 °F", "Temp 100.2 F" and "100.2" are one reading:
    compared by the number, plus its kind when the reader named it."""
    numbers = _MEASURE.findall(fix_ocr_digits(value))
    kind = next((k for k, p in _VITAL_KINDS if p.search(value)), "")
    return f"{kind}:{'/'.join(numbers)}" if kind else "/".join(numbers)


def _same_vital(a: str, b: str) -> bool:
    ka, kb = _vital_key(a), _vital_key(b)
    na, nb = ka.split(":")[-1], kb.split(":")[-1]
    kind_a, kind_b = (k.split(":")[0] if ":" in k else "" for k in (ka, kb))
    return na == nb != "" and (not kind_a or not kind_b or kind_a == kind_b)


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


def _vital_rows(sources: dict[str, dict]) -> list[dict]:
    """Other vitals are matched by measurement, not wording; a label with
    no reading ("SpO2 (%)", a copied column header) is not a value."""
    per_source = {
        s: [v for v in _as_str_list(_as_dict(f.get("vitals")).get("other")) if _MEASURE.search(v)]
        for s, f in sources.items()
    }
    groups: list[list[str]] = []
    for items in per_source.values():
        for item in items:
            g = next((g for g in groups if _same_vital(g[0], item)), None)
            (g.append(item) if g else groups.append([item]))
    rows = []
    for g in groups:
        label = Counter(g).most_common(1)[0][0]
        matched = {src: next((it for it in items if _same_vital(g[0], it)), None) for src, items in per_source.items()}
        key = _vital_key(g[0])
        rows.append(_vote_row(f"vitals.other[{label}]", matched,
                              keys={src: key for src, v in matched.items() if v is not None}))
    return rows


def _med_key(name: str) -> str:
    """Medications group by lexicon identity when a reading is a confident
    (typo-level) match, otherwise by their core name. "MET-foromin" and
    "Metformin" are one drug; Prednisone and Prednisolone stay two."""
    return confident_drug(name) or _drug_key(name)


def _same_drug(a: str, b: str) -> bool:
    """Two known drugs are the same only if they are the same drug: string
    similarity must not merge look-alikes (Prednisone / Prednisolone)."""
    known = canonical_names()
    if a in known and b in known:
        return a == b
    return _same_content(a, b)


def _medication_rows(sources: dict[str, dict]) -> list[dict]:
    meds = {src: _as_med_list(f.get("medications")) for src, f in sources.items()}
    rows = []
    clusters = _Clusters(_same_drug)
    for ms in meds.values():
        for m in ms:
            clusters.add(_med_key(_as_str(m["name"])))
    for i in range(len(clusters)):
        label = clusters.representative(i)
        matched = {
            src: next(
                (m for m in meds[src] if clusters.find(_med_key(_as_str(m["name"]))) == i), None
            )
            for src in sources
        }
        rows.append(
            _vote_row(
                f"medications[{label}]",
                {src: _as_str(m["name"]) if m else None for src, m in matched.items()},
                keys={src: _med_key(_as_str(m["name"])) for src, m in matched.items() if m},
            )
        )
        # Dose/frequency are only compared among sources that found the
        # drug at all -- otherwise a missed drug is penalized twice.
        present = {src: m for src, m in matched.items() if m is not None}
        if len(present) >= 2:
            for attr in ("dose", "frequency"):
                values = {src: _as_str(m.get(attr)) for src, m in present.items()}
                row = _vote_row(
                    f"medications[{label}].{attr}",
                    values,
                    keys={src: frequency_vote_key(v) for src, v in values.items() if v}
                    if attr == "frequency" else None,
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
        *_vital_rows(sources),
        *_list_rows("allergies", {s: _as_str_list(f.get("allergies")) for s, f in sources.items()},
                    key=_allergy_key),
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
