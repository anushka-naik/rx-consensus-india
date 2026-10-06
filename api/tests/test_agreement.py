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
