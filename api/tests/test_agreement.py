"""Tests for the field-level agreement comparison across MedGemma
extractions -- pure logic, no model calls."""

from pipeline.agreement import compare_extractions


def _fields(**overrides) -> dict:
    base = {
        "patient": {"name": "Ramesh Kumar", "age": "45"},
        "conditions": ["Hypertension"],
        "medications": [{"name": "Amlodipine", "dose": "5 mg", "frequency": "OD"}],
        "vitals": {"bp": "140/90", "pulse": None, "other": []},
        "allergies": [],
    }
    base.update(overrides)
    return base


def _row(result: dict, field: str) -> dict:
    return next(r for r in result["rows"] if r["field"] == field)


def test_identical_extractions_all_agree():
    result = compare_extractions({"a": _fields(), "b": _fields(), "c": _fields()})

    assert result["sources"] == ["a", "b", "c"]
    assert {r["level"] for r in result["rows"]} == {"agree"}
    assert result["summary"]["agreement_rate"] == 1.0
    assert all(r["entropy"] == 0.0 for r in result["rows"])


def test_fields_absent_everywhere_are_omitted():
    result = compare_extractions({"a": _fields(), "b": _fields()})
    assert not any(r["field"] == "vitals.pulse" for r in result["rows"])


def test_normalization_and_fuzzy_match_count_as_agreement():
    result = compare_extractions(
        {
            "a": _fields(patient={"name": "Ramesh Kumar", "age": "45"}),
            "b": _fields(patient={"name": "ramesh  kumar.", "age": "45"}),
            "c": _fields(patient={"name": "Ramesh Kumr", "age": "45"}),
        }
    )
    assert _row(result, "patient.name")["level"] == "agree"


def test_two_of_three_is_majority_with_consensus_value():
    result = compare_extractions(
        {
            "a": _fields(vitals={"bp": "140/90", "pulse": None, "other": []}),
            "b": _fields(vitals={"bp": "140/90", "pulse": None, "other": []}),
            "c": _fields(vitals={"bp": "110/70", "pulse": None, "other": []}),
        }
    )
    row = _row(result, "vitals.bp")
    assert row["level"] == "majority"
    assert row["consensus"] == "140/90"
    assert row["support"] == 2 and row["n"] == 3
    assert 0.0 < row["entropy"] < 1.0


def test_value_only_one_source_found_is_conflict():
    result = compare_extractions(
        {
            "a": _fields(allergies=["Penicillin"]),
            "b": _fields(),
            "c": _fields(),
        }
    )
    row = _row(result, "allergies[Penicillin]")
    assert row["level"] == "conflict"
    assert row["values"] == {"a": "Penicillin", "b": None, "c": None}


def test_medications_matched_by_name_then_dose_compared():
    result = compare_extractions(
        {
            "a": _fields(medications=[{"name": "Amlodipine", "dose": "5 mg", "frequency": "OD"}]),
            "b": _fields(medications=[{"name": "Amlodipin", "dose": "10 mg", "frequency": "OD"}]),
        }
    )
    assert _row(result, "medications[Amlodipine]")["level"] == "agree"
    assert _row(result, "medications[Amlodipine].dose")["level"] == "conflict"
    assert _row(result, "medications[Amlodipine].frequency")["level"] == "agree"


def test_error_and_missing_sources_are_excluded():
    result = compare_extractions(
        {
            "a": _fields(),
            "b": {"error": "model did not return valid JSON", "raw": "..."},
            "c": None,
            "d": _fields(),
        }
    )
    assert result["sources"] == ["a", "d"]
    assert result["excluded"] == {"b": "model did not return valid JSON", "c": "no output"}


def test_fewer_than_two_usable_sources_reports_note_instead_of_rows():
    result = compare_extractions({"a": _fields(), "b": None})
    assert result["rows"] == []
    assert "at least two" in result["note"]


def test_malformed_schema_does_not_crash():
    weird = {"patient": None, "medications": ["Paracetamol 500"], "conditions": "Fever", "vitals": []}
    result = compare_extractions({"a": weird, "b": _fields()})
    assert result["sources"] == ["a", "b"]


def test_devanagari_values_are_compared_not_erased():
    result = compare_extractions(
        {
            "a": _fields(patient={"name": "रमेश कुमार", "age": "45"}),
            "b": _fields(patient={"name": "सुरेश वर्मा", "age": "45"}),
        }
    )
    assert _row(result, "patient.name")["level"] == "conflict"

    result = compare_extractions(
        {
            "a": _fields(patient={"name": "रमेश कुमार", "age": "45"}),
            "b": _fields(patient={"name": "रमेश कुमार।", "age": "45"}),
        }
    )
    assert _row(result, "patient.name")["level"] == "agree"


def test_medication_names_match_despite_dosage_form_and_strength():
    result = compare_extractions(
        {
            "a": _fields(medications=[{"name": "Paracetamol", "dose": "650 mg", "frequency": "TDS"}]),
            "b": _fields(medications=[{"name": "Tab. Paracetamol 650 mg", "dose": None, "frequency": "TDS"}]),
            "c": _fields(medications=[{"name": "Syr. Levocetirizine 5 ml दिन में 2 बार"}]),
        }
    )
    para = _row(result, "medications[Paracetamol]")
    assert para["level"] == "majority"
    assert para["values"]["b"] == "Tab. Paracetamol 650 mg"
    assert any(r["field"] == "medications[Levocetirizine]" for r in result["rows"])


def test_age_compared_by_number_only():
    result = compare_extractions(
        {
            "a": _fields(patient={"name": "X", "age": "45"}),
            "b": _fields(patient={"name": "X", "age": "45 years"}),
            "c": _fields(patient={"name": "X", "age": "45 yrs"}),
        }
    )
    assert _row(result, "patient.age")["level"] == "agree"
    result = compare_extractions(
        {"a": _fields(patient={"name": "X", "age": "45"}), "b": _fields(patient={"name": "X", "age": "54 years"})}
    )
    assert _row(result, "patient.age")["level"] == "conflict"


def test_rows_expose_the_vote_so_entropy_can_be_recomputed():
    import math
    result = compare_extractions({
        "a": {"patient": {"name": "Kavita Mishra"}},
        "b": {"patient": {"name": "Kavita Misra"}},
        "c": {"patient": {"name": "Neha Gupta"}},
        "d": {"patient": {"name": None}},
    })
    row = next(r for r in result["rows"] if r["field"] == "patient.name")
    assert sorted(map(sorted, (c["sources"] for c in row["clusters"]))) == [["a", "b"], ["c"]]
    assert row["absent"] == ["d"]
    shares = [len(c["sources"]) / row["n"] for c in row["clusters"]] + [len(row["absent"]) / row["n"]]
    recomputed = -sum(p * math.log(p) for p in shares if p) / math.log(row["n"])
    assert round(recomputed, 3) == row["entropy"]


def test_dose_units_must_match():
    """50 mg and 50 mcg differ 1000-fold; they must never count as agreement."""
    from pipeline.agreement import _same
    assert not _same("50 mg", "50 mcg")
    assert not _same("1 g", "1 mg")
    assert _same("500 mcg", "500 µg")  # same unit, two spellings
    assert _same("5 ml", "5 mL")
    assert _same("850 mg", "850mg")
    assert _same("98.4 F", "98.4°F")


def test_dose_unit_disagreement_is_a_conflict():
    result = compare_extractions({
        "a": _fields(medications=[{"name": "Levothyroxine", "dose": "50 mcg", "frequency": "OD"}]),
        "b": _fields(medications=[{"name": "Levothyroxine", "dose": "50 mg", "frequency": "OD"}]),
    })
    assert _row(result, "medications[Levothyroxine].dose")["level"] == "conflict"


def test_equivalent_frequencies_agree():
    result = compare_extractions({
        "a": _fields(medications=[{"name": "Metformin", "dose": "500 mg", "frequency": "BD"}]),
        "b": _fields(medications=[{"name": "Metformin", "dose": "500 mg", "frequency": "1-0-1"}]),
        "c": _fields(medications=[{"name": "Metformin", "dose": "500 mg", "frequency": "Twice a day (after meals)"}]),
    })
    assert _row(result, "medications[Metformin].frequency")["level"] == "agree"


def test_different_frequencies_still_conflict():
    from pipeline.agreement import _frequency_key
    assert _frequency_key("OD") != _frequency_key("BD")
    assert _frequency_key("1-1-1") == "3/day"
    assert _frequency_key("SOS") == _frequency_key("as needed")
    assert _frequency_key("weekly") != _frequency_key("daily")


def test_vitamin_names_keep_their_number():
    from pipeline.agreement import _drug_key
    assert _drug_key("Calcium + Vitamin D3") == "Calcium + Vitamin D3"
    assert _drug_key("Vitamin B12 1500 mcg") == "Vitamin B12"
    assert _drug_key("Tab. Paracetamol 650 mg") == "Paracetamol"


def test_a_vague_allergy_does_not_swallow_a_specific_one():
    result = compare_extractions({
        "a": _fields(allergies=["Sulfa drug allergy"]),
        "b": _fields(allergies=["allergy to drugs"]),
    })
    assert not [r for r in result["rows"] if r["field"].startswith("allergies") and r["level"] == "agree"]


def test_times_of_day_count_as_frequency():
    from pipeline.agreement import _frequency_key
    assert _frequency_key("1 tablet morning on an empty stomach") == "1/day"
    assert _frequency_key("at night") == "1/day"
    assert _frequency_key("morning and night") == "2/day"
    assert _frequency_key("When there is pain") == "as needed"
    assert _frequency_key("twice a day (after meals)") == "2/day"


def test_allergen_synonyms_agree_but_sulfur_is_not_sulfa():
    result = compare_extractions({
        "a": _fields(allergies=["Allergy to sulfa drugs"]),
        "b": _fields(allergies=["sulfonamide drugs"]),
        "c": _fields(allergies=["sulfur drugs allergy"]),
    })
    rows = [r for r in result["rows"] if r["field"].startswith("allergies")]
    assert max(r["support"] for r in rows) == 2
    assert len(rows) == 2


def test_consensus_shows_what_was_written_not_the_comparison_key():
    result = compare_extractions({
        "a": _fields(medications=[{"name": "Metformin", "dose": "500 mg", "frequency": "twice a day"}]),
        "b": _fields(medications=[{"name": "Metformin", "dose": "500 mg", "frequency": "twice a day"}]),
        "c": _fields(medications=[{"name": "Metformin", "dose": "500 mg", "frequency": "BD"}]),
    })
    row = _row(result, "medications[Metformin].frequency")
    assert row["level"] == "agree" and row["consensus"] == "twice a day"


def test_weekly_is_never_daily():
    """Daily Methotrexate in place of weekly is a known fatal error."""
    from pipeline.agreement import _frequency_key
    for weekly in ["Once a week", "once weekly", "1 time a week", "Weekly on Sunday", "सप्ताह में 1 बार"]:
        assert _frequency_key(weekly) == "1/week", weekly
    assert _frequency_key("twice a week") == "2/week"
    assert _frequency_key("once a day") == "1/day"
    result = compare_extractions({
        "a": _fields(medications=[{"name": "Methotrexate", "dose": "7.5 mg", "frequency": "Once a week"}]),
        "b": _fields(medications=[{"name": "Methotrexate", "dose": "7.5 mg", "frequency": "Once a day"}]),
    })
    assert _row(result, "medications[Methotrexate].frequency")["level"] == "conflict"


def test_other_vitals_match_by_measurement():
    result = compare_extractions({
        "a": _fields(vitals={"bp": None, "pulse": None, "other": ["99", "Temperature: 100.2 °F"]}),
        "b": _fields(vitals={"bp": None, "pulse": None, "other": ["SPO2(%) : 99", "Temp 100.2 F"]}),
        "c": _fields(vitals={"bp": None, "pulse": None, "other": ["SpO2 (%)", "100.2"]}),
    })
    rows = [r for r in result["rows"] if r["field"].startswith("vitals.other")]
    assert sorted(r["support"] for r in rows) == [2, 3]  # the bare header "SpO2 (%)" is not a value


def test_ocr_digit_slips_and_missing_units_still_match():
    from pipeline.agreement import _same
    assert _same("50O MG", "500 mg")
    assert _same("500", "500 MG")
    assert not _same("50 mg", "500 mg")
    assert not _same("5 ml", "5 mg")


def test_null_text_is_an_absent_vote():
    result = compare_extractions({"a": _fields(allergies=["null"]), "b": _fields(allergies=[])})
    assert not [r for r in result["rows"] if r["field"].startswith("allergies")]


def test_a_quantity_in_the_frequency_field_is_not_a_frequency_vote():
    result = compare_extractions({
        "a": _fields(medications=[{"name": "Metformin", "dose": "500 mg", "frequency": "1 tablet"}]),
        "b": _fields(medications=[{"name": "Metformin", "dose": "500 mg", "frequency": "1 tablet after meals"}]),
        "c": _fields(medications=[{"name": "Metformin", "dose": "500 mg", "frequency": "morning and evening"}]),
    })
    row = _row(result, "medications[Metformin].frequency")
    assert row["consensus"] is None or row["consensus"] == "morning and evening"
    assert sorted(row["absent"]) == ["a", "b"]
    assert row["values"]["a"] == "1 tablet"  # still shown as written


def test_misspelled_and_hyphenated_drug_names_group_with_the_drug():
    result = compare_extractions({
        "a": _fields(medications=[{"name": "Metformin", "dose": "500 mg", "frequency": "BD"}]),
        "b": _fields(medications=[{"name": "MET-foromin", "dose": "500 mg", "frequency": "BD"}]),
        "c": _fields(medications=[{"name": "Prednisone", "dose": "5 mg", "frequency": "OD"}]),
        "d": _fields(medications=[{"name": "Prednisolone", "dose": "5 mg", "frequency": "OD"}]),
    })
    names = {r["field"]: r["support"] for r in result["rows"] if r["field"].startswith("medications[") and r["field"].endswith("]")}
    assert names["medications[Metformin]"] == 2
    assert len(names) == 3  # Prednisone and Prednisolone are not merged


def test_present_only_ablation_needs_two_readers():
    result = compare_extractions({
        "a": _fields(allergies=["Penicillin"]), "b": _fields(allergies=["Penicillin"]),
        "c": _fields(allergies=[]), "d": _fields(allergies=[]), "e": _fields(allergies=[]),
    })
    row = next(r for r in result["rows"] if r["field"].startswith("allergies"))
    assert row["consensus"] is None and row["present_consensus"] == "Penicillin"
    lone = compare_extractions({"a": _fields(allergies=["Penicillin"]), "b": _fields(allergies=[])})
    assert next(r for r in lone["rows"] if r["field"].startswith("allergies"))["present_consensus"] is None
