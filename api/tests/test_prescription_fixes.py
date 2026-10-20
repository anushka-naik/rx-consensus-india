from pipeline.agreement import compare_extractions
from pipeline.clinical_glossary import normalize_clinical_terms
from pipeline.extraction_medgemma import parse_json_text


def test_fenced_json_is_parsed():
    assert parse_json_text('```json\n{"a": 1}\n```') == {"a": 1}
    assert parse_json_text('{"a": 2}') == {"a": 2}


def test_truncated_json_is_reported_not_silently_accepted():
    assert "error" in parse_json_text('```json\n{"a": [1,')


def test_condition_glosses_and_type_prefix_agree():
    patient = {"name": "X"}
    result = compare_extractions({
        "a": {"patient": patient, "conditions": ["Hypertension"]},
        "b": {"patient": patient, "conditions": ["Hypertension (High Blood Pressure)", "Type 2 Diabetes"]},
        "c": {"patient": patient, "conditions": ["Diabetes"]},
    })
    levels = {r["field"]: r["level"] for r in result["rows"] if r["field"].startswith("conditions")}
    assert levels == {"conditions[Hypertension]": "majority", "conditions[Diabetes]": "majority"}


def test_glossary_normalizes_units_and_frequencies():
    assert normalize_clinical_terms("1 गोली") == "1 tablet"
    assert normalize_clinical_terms("दिन में 2 बार (खाने के बाद)") == "twice a day (after meals)"
    assert normalize_clinical_terms("टेलमिसार्टन 40 मि.ग्र.") == "टेलमिसार्टन 40 mg"
    assert normalize_clinical_terms("500 मिग्रा") == "500 mg"


def test_formatting_only_differences_are_not_conflicts():
    from pipeline.agreement import _same
    assert _same("150/95 mmHg", "150 95 mmHg")
    assert _same("Seasonal Allergy", "(Seasonal Allergy)")
    assert _same("Seema Yadav", "Seema  Yadav.")
    assert _same("मेटफॉर्मिन", "मेटफॉर्मिन‌")
    assert _same("88/min", "88 /min")


def test_same_allergy_written_three_ways_is_one_row():
    from pipeline.agreement import compare_extractions
    result = compare_extractions({
        "a": {"allergies": ["Penicillin"]},
        "b": {"allergies": ["Penicillin allergy"]},
        "c": {"allergies": ["Allergy to penicillin"]},
    })
    rows = [r for r in result["rows"] if r["field"].startswith("allergies")]
    assert len(rows) == 1
    assert rows[0]["level"] == "agree"


def test_different_content_is_still_a_conflict():
    from pipeline.agreement import compare_extractions
    result = compare_extractions({
        "a": {"patient": {"age": "42"}},
        "b": {"patient": {"age": "52"}},
    })
    assert any(r["level"] == "conflict" for r in result["rows"])
