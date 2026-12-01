"""Clinical plausibility checks on the record the vote proposes.

These checks never change a value. They read the consensus of each row and
raise a flag for a person to look at when the record, as read, would be
dangerous if it were right: a weekly-only drug read as daily, a drug the
patient is listed as allergic to, a dose over the usual adult daily maximum,
or a microgram drug written in milligrams. A flag can mean the reading is
wrong or the prescription is; either way a person should check it.

The tables are deliberately small and conservative, limited to well-known
rules. They are a review aid, not a clinical decision support system.
"""

from __future__ import annotations

import re
from functools import lru_cache

from pipeline.agreement import _frequency_key, fix_ocr_digits
from pipeline.drug_lexicon import confident_drug

# Drugs dosed once a week; daily dosing is a known cause of fatal overdose.
WEEKLY_ONLY = {"methotrexate", "alendronate", "risedronate"}

# Usual adult maximum per day (mg). Conservative upper limits.
MAX_DAILY_MG = {
    "paracetamol": 4000, "ibuprofen": 3200, "diclofenac": 150, "aspirin": 4000,
    "metformin": 2550, "glimepiride": 8, "amlodipine": 10, "atorvastatin": 80,
    "losartan": 100, "telmisartan": 80, "pantoprazole": 80, "omeprazole": 40,
    "methotrexate": 25,  # per week, checked only when read as weekly
}

# Drugs whose strength is in micrograms; "50 mg" of these is implausible.
MICROGRAM_DRUGS = {"levothyroxine": 300, "cyanocobalamin": 5000, "cholecalciferol": 2000}

# Allergy (as written, lower case) -> drug-name stems that belong to that class.
ALLERGY_CLASSES = {
    "penicillin": ("penicillin", "amoxicillin", "amoxycillin", "ampicillin", "cloxacillin",
                   "piperacillin", "augmentin", "amoxiclav"),
    "sulfa": ("sulfamethoxazole", "cotrimoxazole", "co-trimoxazole", "sulfasalazine", "septran", "bactrim"),
    "sulfonamide": ("sulfamethoxazole", "cotrimoxazole", "co-trimoxazole", "sulfasalazine", "septran", "bactrim"),
    "aspirin": ("aspirin", "ecosprin"),
    "nsaid": ("ibuprofen", "diclofenac", "naproxen", "aspirin", "ketorolac", "aceclofenac", "mefenamic"),
    "cephalosporin": ("cefixime", "ceftriaxone", "cefuroxime", "cefpodoxime", "cephalexin", "cefadroxil"),
}

_ROW = re.compile(r"^medications\[(.*)\](?:\.(dose|frequency))?$")
_STRENGTH = re.compile(r"(\d+(?:\.\d+)?)\s*(mcg|µg|μg|mg|g)\b", re.IGNORECASE)


@lru_cache(maxsize=4096)
def _drug_id(name: str) -> str:
    canonical = confident_drug(name)
    return (canonical or name).lower()


def _per_day(freq: str | None) -> tuple[float | None, bool]:
    """(doses per day, is weekly) from the frequency text, if it parses."""
    if not freq:
        return None, False
    key = _frequency_key(freq)
    m = re.fullmatch(r"(\d+)/(day|week)", key)
    if not m:
        return None, False
    n = int(m.group(1))
    return (n / 7, True) if m.group(2) == "week" else (float(n), False)


def _strength_mg(dose: str | None) -> tuple[float | None, str | None]:
    if not dose:
        return None, None
    m = _STRENGTH.search(fix_ocr_digits(dose))
    if not m:
        return None, None
    value, unit = float(m.group(1)), m.group(2).lower()
    mg = value / 1000 if unit in ("mcg", "µg", "μg") else value * 1000 if unit == "g" else value
    return mg, unit


def _medications(rows: list[dict]) -> dict[str, dict]:
    meds: dict[str, dict] = {}
    for row in rows:
        m = _ROW.match(row["field"])
        if not m:
            continue
        item, attr = m.group(1), m.group(2) or "name"
        med = meds.setdefault(item, {"name": None, "dose": None, "frequency": None, "fields": {}})
        med["fields"][attr] = row["field"]
        if row.get("consensus"):
            med[attr] = row["consensus"]
    return {k: v for k, v in meds.items() if v["name"]}


def check_record(rows: list[dict]) -> list[dict]:
    """Flags for the consensus record; empty when nothing looks dangerous."""
    flags: list[dict] = []
    meds = _medications(rows)
    allergies = [(row["field"], row["consensus"]) for row in rows
                 if row["field"].startswith("allergies[") and row.get("consensus")]

    for med in meds.values():
        drug = _drug_id(med["name"])
        per_day, weekly = _per_day(med["frequency"])
        mg, unit = _strength_mg(med["dose"])
        fields = list(med["fields"].values())

        if drug in WEEKLY_ONLY and per_day is not None and not weekly:
            flags.append({"kind": "weekly_drug_daily", "severity": "critical", "fields": fields,
                          "message": f"{med['name']} is normally taken once a week, but the frequency reads "
                                     f"“{med['frequency']}”. Daily dosing is a known cause of fatal overdose."})

        if drug in MICROGRAM_DRUGS and mg is not None and unit not in ("mcg", "µg", "μg") \
                and mg * 1000 > MICROGRAM_DRUGS[drug]:
            flags.append({"kind": "microgram_unit", "severity": "critical", "fields": fields,
                          "message": f"{med['name']} is dosed in micrograms; “{med['dose']}” would be "
                                     f"{mg * 1000:g} mcg. Check whether mcg was read as mg."})

        limit = MAX_DAILY_MG.get(drug)
        if limit and mg is not None and per_day is not None:
            total = mg * (per_day * 7 if weekly else per_day)
            period = "week" if weekly else "day"
            if (weekly or drug not in WEEKLY_ONLY) and total > limit * 1.0001:
                flags.append({"kind": "over_max_dose", "severity": "warning", "fields": fields,
                              "message": f"{med['name']} {med['dose']} × {med['frequency']} ≈ {total:g} mg per {period}, "
                                         f"above the usual adult maximum of {limit:g} mg."})

        name_l = med["name"].lower()
        for allergy_field, allergy in allergies:
            a = allergy.lower()
            for cls, stems in ALLERGY_CLASSES.items():
                if cls in a and any(s in name_l or s == drug for s in stems):
                    flags.append({"kind": "allergy_conflict", "severity": "critical",
                                  "fields": fields + [allergy_field],
                                  "message": f"{med['name']} is prescribed, and the patient is listed as allergic "
                                             f"to {allergy} ({cls} class)."})
                    break
    return flags


def check_readers(rows: list[dict]) -> dict[str, list[dict]]:
    """The same checks on each reader's own record, as if it were trusted alone."""
    sources = sorted({s for row in rows for s in row.get("values", {})})
    return {src: check_record([{"field": r["field"], "consensus": r.get("values", {}).get(src)} for r in rows])
            for src in sources}
