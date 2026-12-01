"""Scores extracted fields against a hand-written answer key.

The unit of scoring is one *answer-key item*: the patient's name, age, each
condition, each medication's name, dose and frequency, BP, pulse, each other
vital and each allergy. Every item is one of

    correct  the reader gave a value that matches the key
    wrong    the reader gave a value that does not match
    missed   the reader gave nothing for it

and, separately, *extra* items are things a reader listed that are not on the
page at all (a hallucinated drug or condition).

Matching uses the same rules as the agreement step (agreement.py): numbers and
units must both match, frequencies compare as doses per day, drugs compare by
lexicon identity, so scoring and voting never disagree about what "the same"
means. Two leniencies are deliberate and reported in the UI:

  * dose: a reading is correct if it states the strength or the quantity the
    key gives for that drug ("500 mg" or "1 tablet" for "Metformin 500 mg, 1
    tablet"), since prescriptions put either in the dose column;
  * name: honorifics are ignored and a fuzzy ratio >= 85 is accepted, to allow
    transliteration ("Suneeta" / "Sunita").
"""

from __future__ import annotations

import re
from collections import Counter

from rapidfuzz import fuzz

from pipeline.agreement import (
    _allergy_key,
    _condition_key,
    _drug_key,
    _frequency_key,
    _norm,
    _same,
    _same_content,
    fix_ocr_digits,
)
from pipeline.drug_lexicon import match_drug

NAME_THRESHOLD = 85
_HONORIFIC = re.compile(r"^\s*(mr|mrs|ms|miss|shri|smt|sri|master|dr)\.?\s+|^\s*(श्रीमती|श्री|कुमारी)\s*", re.IGNORECASE)
_NONE = re.compile(r"^\s*(none|nil|no|nkda|n/?a|not known|none known|no known.*|-)\s*\.?\s*$", re.IGNORECASE)
_NUMBER = re.compile(r"(?<![A-Za-z])\d+(?:\.\d+)?")
_STRENGTH = re.compile(r"\d+(?:\.\d+)?\s*(?:mg|mcg|µg|g|ml|iu|units?)\b", re.IGNORECASE)


# --- value comparison ------------------------------------------------------

def _s(value) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _numbers(value: str) -> list[str]:
    return [n.rstrip("0").rstrip(".") if "." in n else n for n in _NUMBER.findall(fix_ocr_digits(value))]


def same_name(a: str, b: str) -> bool:
    na, nb = (_norm(_HONORIFIC.sub("", v)) for v in (a, b))
    return na == nb or fuzz.ratio(na, nb) >= NAME_THRESHOLD


def same_age(a: str, b: str) -> bool:
    return _numbers(a)[:1] == _numbers(b)[:1] != []


def same_measure(a: str, b: str) -> bool:
    """BP, pulse, temperature...: the numbers decide."""
    return _numbers(a) == _numbers(b) != []


def same_drug(a: str, b: str) -> bool:
    ma, mb = match_drug(a), match_drug(b)
    if ma and mb:
        return ma.canonical == mb.canonical
    return _same_content(_drug_key(a), _drug_key(b))


def same_condition(a: str, b: str) -> bool:
    return _same_content(_condition_key(a), _condition_key(b))


def same_frequency(a: str, b: str) -> bool:
    ka, kb = _frequency_key(a), _frequency_key(b)
    if ka != a and kb != b:  # both understood as a dosing rate
        return ka == kb
    return _same_content(a, b)


def same_allergy(a: str, b: str) -> bool:
    return _same_content(_allergy_key(a), _allergy_key(b))


def _strength(name: str | None) -> str | None:
    m = _STRENGTH.search(name or "")
    return m.group(0) if m else None


def same_dose(pred_dose, pred_name, truth_dose, truth_name) -> bool:
    truth = {v for v in (_s(truth_dose), _strength(truth_name), _strength(_s(truth_dose))) if v}
    pred = {v for v in (_s(pred_dose), _strength(_s(pred_name)), _strength(_s(pred_dose))) if v}
    return any(_same(p, t) or same_measure(p, t) and _units_agree(p, t) for p in pred for t in truth)


def _units_agree(a: str, b: str) -> bool:
    from pipeline.agreement import _units
    ua, ub = _units(a), _units(b)
    return not ua or not ub or ua == ub


def _is_none(values: list[str]) -> bool:
    return all(_NONE.match(v) for v in values)


# --- scoring one record ----------------------------------------------------

def _as_list(value) -> list:
    if isinstance(value, list):
        return value
    return [] if value is None else [value]


def _strings(value) -> list[str]:
    return [s for s in (_s(v) for v in _as_list(value) if not isinstance(v, (dict, list))) if s]


def _meds(value) -> list[dict]:
    out = []
    for m in _as_list(value):
        if isinstance(m, str):
            m = {"name": m}
        if isinstance(m, dict) and _s(m.get("name")):
            out.append(m)
    return out


def _item(field: str, truth, predicted, ok: bool | None) -> dict:
    status = "missed" if predicted in (None, "", []) else ("correct" if ok else "wrong")
    return {"field": field, "truth": truth, "predicted": predicted, "status": status}


def score_record(pred: dict | None, truth: dict) -> dict:
    """Item-by-item comparison of one reader's fields with the answer key."""
    pred = pred if isinstance(pred, dict) else {}
    items: list[dict] = []
    extras: list[dict] = []

    p_patient, t_patient = pred.get("patient") or {}, truth.get("patient") or {}
    for key, same in (("name", same_name), ("age", same_age)):
        t, p = _s(t_patient.get(key)), _s(p_patient.get(key))
        if t:
            items.append(_item(f"patient.{key}", t, p, p is not None and same(p, t)))

    def match_list(field, truth_values, pred_values, same):
        used = set()
        for t in truth_values:
            hit = next((i for i, p in enumerate(pred_values) if i not in used and same(p, t)), None)
            if hit is not None:
                used.add(hit)
            items.append(_item(f"{field}[{t}]", t, pred_values[hit] if hit is not None else None, hit is not None))
        extras.extend({"field": field, "predicted": p} for i, p in enumerate(pred_values) if i not in used)

    match_list("conditions", _strings(truth.get("conditions")), _strings(pred.get("conditions")), same_condition)

    t_meds, p_meds = _meds(truth.get("medications")), _meds(pred.get("medications"))
    used: set[int] = set()
    for tm in t_meds:
        hit = next((i for i, pm in enumerate(p_meds) if i not in used and same_drug(pm["name"], tm["name"])), None)
        label = f"medications[{tm['name']}]"
        if hit is None:
            items.append(_item(label, tm["name"], None, False))
            for attr in ("dose", "frequency"):
                if _s(tm.get(attr)):
                    items.append(_item(f"{label}.{attr}", tm.get(attr), None, False))
            continue
        used.add(hit)
        pm = p_meds[hit]
        items.append(_item(label, tm["name"], pm["name"], True))
        if _s(tm.get("dose")) or _strength(tm["name"]):
            items.append(_item(f"{label}.dose", tm.get("dose") or _strength(tm["name"]), _s(pm.get("dose")),
                               same_dose(pm.get("dose"), pm.get("name"), tm.get("dose"), tm["name"])))
        if _s(tm.get("frequency")):
            pf = _s(pm.get("frequency"))
            items.append(_item(f"{label}.frequency", tm["frequency"], pf, pf is not None and same_frequency(pf, tm["frequency"])))
    extras.extend({"field": "medications", "predicted": pm["name"]} for i, pm in enumerate(p_meds) if i not in used)

    p_vitals, t_vitals = pred.get("vitals") or {}, truth.get("vitals") or {}
    for key in ("bp", "pulse"):
        t, p = _s(t_vitals.get(key)), _s(p_vitals.get(key))
        if t:
            items.append(_item(f"vitals.{key}", t, p, p is not None and same_measure(p, t)))
    match_list("vitals.other", _strings(t_vitals.get("other")), _strings(p_vitals.get("other")), same_measure)

    t_all, p_all = _strings(truth.get("allergies")), _strings(pred.get("allergies"))
    if not t_all or _is_none(t_all):
        ok = not p_all or _is_none(p_all)
        items.append({"field": "allergies", "truth": "none", "predicted": p_all or [],
                      "status": "correct" if ok else "wrong"})
    else:
        match_list("allergies", t_all, [p for p in p_all if not _NONE.match(p)], same_allergy)

    counts = Counter(i["status"] for i in items)
    total = len(items)
    return {
        "items": items,
        "extras": extras,
        "correct": counts["correct"],
        "wrong": counts["wrong"],
        "missed": counts["missed"],
        "extra": len(extras),
        "total": total,
        "accuracy": round(counts["correct"] / total, 3) if total else None,
    }


# --- the consensus, and whether agreement predicts correctness -------------

def consensus_record(rows: list[dict], key: str = "consensus") -> dict:
    """The record the vote proposes: every field that reached a majority.
    key="present_consensus" gives the present-only ablation instead."""
    rec: dict = {"patient": {}, "conditions": [], "medications": [], "vitals": {"other": []}, "allergies": []}
    by_field = {r["field"]: r for r in rows}
    for r in rows:
        f, c = r["field"], r.get(key)
        if c is None:
            continue
        if f in ("patient.name", "patient.age"):
            rec["patient"][f.split(".")[1]] = c
        elif f in ("vitals.bp", "vitals.pulse"):
            rec["vitals"][f.split(".")[1]] = c
        elif f.startswith("conditions["):
            rec["conditions"].append(c)
        elif f.startswith("vitals.other["):
            rec["vitals"]["other"].append(c)
        elif f.startswith("allergies["):
            rec["allergies"].append(c)
        elif f.startswith("medications[") and f.endswith("]"):
            dose = by_field.get(f"{f}.dose", {}).get(key)
            freq = by_field.get(f"{f}.frequency", {}).get(key)
            rec["medications"].append({"name": c, "dose": dose, "frequency": freq})
    return rec


def judge_rows(rows: list[dict], truth: dict) -> list[dict]:
    """For each compared field: was the value the vote proposed correct?
    correct is None when the vote proposed nothing (a conflict)."""
    t_patient, t_vitals = truth.get("patient") or {}, truth.get("vitals") or {}
    t_meds = _meds(truth.get("medications"))
    t_allergies = [a for a in _strings(truth.get("allergies")) if not _NONE.match(a)]
    out = []
    for r in rows:
        f, c = r["field"], r.get("consensus")
        verdict: bool | None = None
        if c is not None:
            if f == "patient.name":
                verdict = bool(_s(t_patient.get("name"))) and same_name(c, t_patient["name"])
            elif f == "patient.age":
                verdict = bool(_s(t_patient.get("age"))) and same_age(c, t_patient["age"])
            elif f in ("vitals.bp", "vitals.pulse"):
                t = _s(t_vitals.get(f.split(".")[1]))
                verdict = bool(t) and same_measure(c, t)
            elif f.startswith("conditions["):
                verdict = any(same_condition(c, t) for t in _strings(truth.get("conditions")))
            elif f.startswith("vitals.other["):
                verdict = any(same_measure(c, t) for t in _strings(t_vitals.get("other")))
            elif f.startswith("allergies["):
                verdict = any(same_allergy(c, t) for t in t_allergies)
            elif f.startswith("medications["):
                m = re.match(r"^medications\[(.*)\](?:\.(dose|frequency))?$", f)
                drug, attr = (m.group(1), m.group(2)) if m else (f, None)
                tm = next((t for t in t_meds if same_drug(drug, t["name"])), None)
                if attr is None:
                    verdict = tm is not None
                elif tm is None:
                    verdict = False
                elif attr == "dose":
                    verdict = same_dose(c, drug, tm.get("dose"), tm["name"])
                else:
                    verdict = bool(_s(tm.get("frequency"))) and same_frequency(c, tm["frequency"])
        out.append({"field": f, "level": r["level"], "support": r["support"], "n": r["n"],
                    "entropy": r["entropy"], "consensus": c, "correct": verdict})
    return out


def evaluate(records: dict[str, dict | None], rows: list[dict], truth: dict) -> dict:
    """Per-reader scores, the consensus score, and per-field verdicts."""
    readers = {src: score_record(fields, truth) for src, fields in records.items()}
    consensus = score_record(consensus_record(rows), truth)
    lenient = score_record(consensus_record(rows, "present_consensus"), truth)
    judged = judge_rows(rows, truth)
    by_level = {}
    for level in ("agree", "majority", "conflict"):
        decided = [j for j in judged if j["level"] == level and j["correct"] is not None]
        by_level[level] = {
            "fields": sum(1 for j in judged if j["level"] == level),
            "decided": len(decided),
            "correct": sum(1 for j in decided if j["correct"]),
        }
    return {"readers": readers, "consensus": consensus, "present_consensus": lenient,
            "rows": judged, "by_level": by_level}
