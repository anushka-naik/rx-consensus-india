"""Scoring against an answer key must reward real readings and catch the
dangerous near-misses (mcg vs mg, weekly vs daily, a doctor's name)."""

import json
from pathlib import Path

from pipeline.agreement import compare_extractions
from pipeline.evaluation import consensus_record, evaluate, score_record

TRUTH = {
    "patient": {"name": "Mr. Sandeep Sharma", "age": "56 years"},
    "conditions": ["Rheumatoid Arthritis (RA)", "Type 2 Diabetes Mellitus"],
    "medications": [
        {"name": "Methotrexate", "dose": "7.5 mg", "frequency": "Once a week"},
        {"name": "Thyronorm (Levothyroxine)", "dose": "50 mcg", "frequency": "Morning on an empty stomach"},
        {"name": "Amlodipine 5 mg", "dose": "1 tablet", "frequency": "Once in the morning"},
    ],
    "vitals": {"bp": "138/86 mmHg", "pulse": "88/min", "other": ["Temperature: 99.1 °F", "SpO2: 97%"]},
    "allergies": ["No known drug allergy (NKDA)"],
}

PERFECT = {
    "patient": {"name": "Sandeep Sharma", "age": "56"},
    "conditions": ["Rheumatoid Arthritis", "Type 2 Diabetes"],
    "medications": [
        {"name": "Methotrexate", "dose": "7.5mg", "frequency": "weekly"},
        {"name": "Levothyroxine", "dose": "50 mcg", "frequency": "once in the morning, empty stomach"},
        {"name": "Amlodipine", "dose": "5 mg", "frequency": "OD morning"},
    ],
    "vitals": {"bp": "138/86", "pulse": "88", "other": ["Temp 99.1 F", "SpO2 97%"]},
    "allergies": [],
}


def _status(result, field):
    return next(i["status"] for i in result["items"] if i["field"] == field)


def test_equivalent_readings_score_as_correct():
    r = score_record(PERFECT, TRUTH)
    assert r["accuracy"] == 1.0, [i for i in r["items"] if i["status"] != "correct"]
    assert r["extra"] == 0


def test_dangerous_near_misses_score_as_wrong():
    bad = json.loads(json.dumps(PERFECT))
    bad["patient"]["name"] = "Dr. Ritesh Malhotra"
    bad["medications"][0]["frequency"] = "once a day"
    bad["medications"][1]["dose"] = "50 mg"
    r = score_record(bad, TRUTH)
    assert _status(r, "patient.name") == "wrong"
    assert _status(r, "medications[Methotrexate].frequency") == "wrong"
    assert _status(r, "medications[Thyronorm (Levothyroxine)].dose") == "wrong"


def test_missing_and_hallucinated_items_are_counted_separately():
    sparse = {"patient": {"name": "Sandeep Sharma", "age": None}, "conditions": [],
              "medications": [{"name": "Loratadine", "dose": None, "frequency": None}],
              "vitals": {"bp": None, "pulse": None, "other": []}, "allergies": ["Penicillin"]}
    r = score_record(sparse, TRUTH)
    assert _status(r, "patient.age") == "missed"
    assert _status(r, "medications[Methotrexate]") == "missed"
    assert {e["predicted"] for e in r["extras"]} == {"Loratadine"}
    assert _status(r, "allergies") == "wrong"


def test_consensus_is_scored_like_a_reader_and_rows_are_judged():
    wrong = json.loads(json.dumps(PERFECT)); wrong["medications"][1]["dose"] = "50 mg"
    agreement = compare_extractions({"a": PERFECT, "b": PERFECT, "c": wrong})
    rec = consensus_record(agreement["rows"])
    assert rec["patient"]["name"] == "Sandeep Sharma"
    result = evaluate({"a": PERFECT, "b": PERFECT, "c": wrong}, agreement["rows"], TRUTH)
    assert result["consensus"]["accuracy"] == 1.0  # the majority outvotes the mg error
    assert result["readers"]["c"]["accuracy"] < 1.0
    dose = next(j for j in result["rows"] if j["field"].endswith(".dose") and "Levothyroxine" in j["field"])
    assert dose["level"] == "majority" and dose["correct"] is True


def test_demo_answer_keys_are_valid():
    demo = Path(__file__).resolve().parents[2] / "samples" / "demo"
    for path in demo.glob("*.truth.json"):
        truth = json.loads(path.read_text())
        assert score_record(truth, truth)["accuracy"] == 1.0, path.name


def test_analysis_endpoint_scores_against_the_samples_answer_key():
    from fastapi.testclient import TestClient
    import api.main
    client = TestClient(api.main.app)
    name = next(s["name"] for s in client.get("/api/samples").json() if s["has_truth"])
    truth = client.get(f"/api/samples/{name}/truth").json()
    rows = compare_extractions({"a": truth, "b": truth})["rows"]
    body = client.post("/api/analysis", json={"records": {"a": truth, "b": truth}, "rows": rows, "sample": name}).json()
    assert body["evaluation"]["consensus"]["accuracy"] == 1.0
    assert body["pairwise"]["pairs"][0]["rate"] == 1.0
    no_key = client.post("/api/analysis", json={"records": {"a": truth, "b": truth}, "rows": rows, "sample": None}).json()
    assert no_key["evaluation"] is None and no_key["pairwise"]["pairs"]


def test_pairwise_agreement_ignores_fields_neither_reader_filled():
    from api.benchmark import pairwise_agreement
    rows = [
        {"values": {"a": "x", "b": "x"}, "clusters": [{"value": "x", "sources": ["a", "b"]}]},
        {"values": {"a": "x", "b": "y"}, "clusters": [{"value": "x", "sources": ["a"]}, {"value": "y", "sources": ["b"]}]},
        {"values": {"a": None, "b": None}, "clusters": []},
    ]
    pair = pairwise_agreement(rows, ["a", "b"])["pairs"][0]
    assert (pair["compared"], pair["agree"]) == (2, 1)
