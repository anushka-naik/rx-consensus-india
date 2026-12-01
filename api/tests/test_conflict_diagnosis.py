from pipeline.agreement import compare_extractions
from pipeline.conflict_diagnosis import diagnose


def _row(values, level="conflict", field="patient.name"):
    return {"field": field, "values": values, "level": level, "n": len(values)}


def test_unknown_drug_name_is_flagged():
    row = _row({"a": "Injection", "b": "Metformin"}, field="medications[X]")
    assert diagnose(row)["cause"] == "unrecognized_drug"


def test_reading_missed_by_all_but_one_reader():
    row = _row({"a": "Smita Yadav", "b": None, "c": None})
    assert diagnose(row)["cause"] == "missed_by_readers"


def test_numbers_differ_when_words_match():
    row = _row({"a": "150/95 mmHg", "b": "150/99 mmHg"}, field="vitals.bp")
    assert diagnose(row)["cause"] == "numbers_differ"


def test_mixed_scripts_are_named():
    row = _row({"a": "सीमा यादव", "b": "Seema Yadav"})
    assert diagnose(row)["cause"] == "script_differs"


def test_small_spelling_difference():
    row = _row({"a": "Telmisartan", "b": "Telmisarton"})
    assert diagnose(row)["cause"] == "spelling_differs"


def test_translation_that_separates_agreeing_readers_is_named():
    row = _row({"a": "Seema Yadav", "b": "Shimi Yadav"})
    before = {"level": "agree"}
    assert diagnose(row, before)["cause"] == "translation_changed"


def test_end_to_end_agreement_rows_carry_a_diagnosis():
    result = compare_extractions({
        "a": {"patient": {"name": "YAAIOT 7 Votoff"}},
        "b": {"patient": {"name": "Seema Yadav"}},
    })
    row = result["rows"][0]
    assert diagnose(row)["label"]


def test_dose_and_frequency_rows_are_not_checked_against_the_drug_list():
    from pipeline.conflict_diagnosis import diagnose
    row = {"field": "medications[Levothyroxine].frequency", "level": "majority", "n": 3,
           "values": {"a": "1 tablet morning", "b": "1 tablet morning", "c": "1 tablet"}}
    assert diagnose(row)["cause"] != "unrecognized_drug"
    name_row = {"field": "medications[Melphalan]", "level": "conflict", "n": 2,
                "values": {"a": "Melphalan", "b": "Metformin"}}
    assert diagnose(name_row)["cause"] == "unrecognized_drug"
