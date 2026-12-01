from pipeline.safety_checks import check_record


def _rows(**fields):
    return [{"field": f, "consensus": v} for f, v in fields.items()]


def med(name, dose=None, freq=None):
    out = {f"medications[{name}]": name}
    if dose is not None:
        out[f"medications[{name}].dose"] = dose
    if freq is not None:
        out[f"medications[{name}].frequency"] = freq
    return out


def kinds(rows):
    return sorted(f["kind"] for f in check_record(rows))


def test_methotrexate_daily_is_critical_weekly_is_fine():
    assert kinds(_rows(**med("Methotrexate", "7.5 mg", "once a day"))) == ["weekly_drug_daily"]
    assert kinds(_rows(**med("Methotrexate", "7.5 mg", "once a week"))) == []
    assert kinds(_rows(**med("Methotrexate", "30 mg", "once a week"))) == ["over_max_dose"]


def test_microgram_drug_in_milligrams():
    assert kinds(_rows(**med("Thyronorm", "50 mg", "once a day"))) == ["microgram_unit"]
    assert kinds(_rows(**med("Thyronorm", "50 mcg", "once a day"))) == []
    # 0.05 mg is the same 50 mcg and plausible.
    assert kinds(_rows(**med("Levothyroxine", "0.05 mg", "once a day"))) == []


def test_daily_maximum():
    assert kinds(_rows(**med("Paracetamol", "650 mg", "three times a day"))) == []
    assert kinds(_rows(**med("Dolo 650", "1000 mg", "QID"))) == []  # exactly 4 g
    assert kinds(_rows(**med("Amlodipine", "10 mg", "twice a day"))) == ["over_max_dose"]


def test_allergy_conflict():
    rows = _rows(**med("Amoxicillin", "500 mg", "TDS"), **{"allergies[Penicillin]": "Penicillin allergy"})
    flags = check_record(rows)
    assert [f["kind"] for f in flags] == ["allergy_conflict"]
    assert "allergies[Penicillin]" in flags[0]["fields"]
    assert kinds(_rows(**med("Amlodipine", "5 mg", "OD"), **{"allergies[Penicillin]": "Penicillin"})) == []


def test_rows_without_consensus_are_ignored():
    rows = [{"field": "medications[Methotrexate]", "consensus": "Methotrexate"},
            {"field": "medications[Methotrexate].frequency", "consensus": None}]
    assert check_record(rows) == []
    assert check_record([]) == []
