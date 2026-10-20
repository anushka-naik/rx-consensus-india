from pipeline.drug_lexicon import apply_lexicon, match_drug


def test_latin_name_with_strength_and_frequency_matches():
    assert match_drug("Metformin 500mg BD").canonical == "Metformin"


def test_brand_alias_maps_to_generic():
    assert match_drug("Amoxycillin").canonical == "Amoxicillin"


def test_devanagari_spelling_matches():
    assert match_drug("मेटफॉर्मिन 500 मिग्र").canonical == "Metformin"


def test_small_misspelling_matches():
    assert match_drug("Metoformin").canonical == "Metformin"


def test_hallucinated_or_unknown_names_stay_unmatched():
    assert match_drug("Injection") is None
    assert match_drug("Methoximethan") is None
    assert match_drug("Tea") is None


def test_short_fragment_does_not_match_a_longer_drug():
    assert match_drug("Levo Centrigin 5 mg") is None


def test_apply_lexicon_replaces_matches_and_annotates_all_medications():
    fields = {
        "medications": [
            {"name": "Metoformin 500 mg", "dose": "500mg", "frequency": "BD"},
            {"name": "Injection", "dose": "40 mg", "frequency": "1 tablet"},
        ],
        "conditions": ["Hypertension"],
    }
    updated, annotations = apply_lexicon(fields)
    assert updated["medications"][0]["name"] == "Metformin"
    assert updated["medications"][0]["dose"] == "500mg"
    assert updated["medications"][1]["name"] == "Injection"
    assert updated["conditions"] == ["Hypertension"]
    assert annotations == [
        {"read_as": "Metoformin 500 mg", "matched": "Metformin", "score": annotations[0]["score"]},
        {"read_as": "Injection", "matched": None, "score": None},
    ]
