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
        {"read_as": "Metoformin 500 mg", "matched": "Metformin", "score": annotations[0]["score"], "applied": True},
        {"read_as": "Injection", "matched": None, "score": None, "applied": False},
    ]


def test_generic_synonyms_and_common_brands_match():
    assert match_drug("Thyroxine 50 mcg").canonical == "Levothyroxine"
    assert match_drug("Acetaminophen").canonical == "Paracetamol"
    assert match_drug("Dolo 650").canonical == "Paracetamol"
    assert match_drug("Albuterol inhaler").canonical == "Salbutamol"
    assert match_drug("Calcium + Vitamin D3").canonical == "Calcium + Vitamin D3"


def test_vitamins_keep_their_letter_and_number():
    assert match_drug("Vitamin D3").canonical == "Cholecalciferol"
    assert match_drug("Vitamin B12").canonical == "Cyanocobalamin"


def test_hindi_units_do_not_block_a_match():
    assert match_drug("मेटफॉर्मिन 500 मि.ग्रा.").canonical == "Metformin"


def test_look_alike_drugs_are_not_confused():
    """Albuterol used to snap to Ethambutol (via its brand alias "Albutol")."""
    assert match_drug("Albuterol").canonical == "Salbutamol"
    assert match_drug("Prednisone").canonical == "Prednisone"
    assert match_drug("Prednisolone").canonical == "Prednisolone"


def test_weak_match_is_a_suggestion_not_a_replacement():
    from pipeline.drug_lexicon import REPLACE_SCORE
    updated, notes = apply_lexicon({"medications": [{"name": "Glimipiridee", "dose": None, "frequency": None}]})
    assert notes[0]["matched"] == "Glimepiride" and notes[0]["score"] < REPLACE_SCORE
    assert notes[0]["applied"] is False
    assert updated["medications"][0]["name"] == "Glimipiridee"


def test_typo_level_match_replaces():
    updated, notes = apply_lexicon({"medications": [{"name": "Prednisolon", "dose": None, "frequency": None}]})
    assert notes[0]["applied"] is True
    assert updated["medications"][0]["name"] == "Prednisolone"


def test_devanagari_spelling_variant_replaces():
    updated, notes = apply_lexicon({"medications": [{"name": "पैरासिटामोल 650", "dose": None, "frequency": None}]})
    assert notes[0]["applied"] is True
    assert updated["medications"][0]["name"] == "Paracetamol"
