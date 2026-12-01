from pipeline.word_benchmark import cer, edit_distance, mcnemar_exact, normalize, score_items, vote, wilson


def test_normalize_keeps_only_devanagari_and_joins_pieces():
    assert normalize("  संकीर्ण\n") == "संकीर्ण"
    assert normalize("प्र हरी।") == "प्रहरी"
    assert normalize("The word is: गा.") == "गा"
    assert normalize("[unreadable]") is None
    assert normalize("214101") is None
    assert normalize("") is None and normalize(None) is None


def test_normalize_is_nfc_and_drops_zero_width_joiners():
    # क़ precomposed (U+0958) and क + nukta must compare equal.
    assert normalize("क़") == normalize("क़")
    assert normalize("क‍ष") == "कष"


def test_cer_counts_no_answer_as_full_error():
    assert edit_distance("कमल", "कमल") == 0
    assert edit_distance("कमल", "कमर") == 1
    assert cer(None, "कमल") == 1.0
    assert round(cer("कम", "कमल"), 3) == round(1 / 3, 3)


def test_vote_uses_the_app_majority_rule():
    v = vote({"a": "राम", "b": "राम", "c": "रास", "d": None, "e": None})
    assert v["support"] == 2 and v["level"] == "conflict"
    assert v["consensus"] is None  # 2 of 5 is not a majority of readers
    assert v["present_consensus"] == "राम"  # 2 of the 3 that answered
    v = vote({"a": "राम", "b": "राम", "c": "राम", "d": "रास", "e": None})
    assert v["level"] == "majority" and v["consensus"] == "राम"
    v = vote({"a": "x", "b": "x"})
    assert v["level"] == "agree" and v["score"] == 1.0


def test_lenient_rule_refuses_a_tie():
    v = vote({"a": "राम", "b": "राम", "c": "रास", "d": "रास", "e": None})
    assert v["consensus"] is None and v["present_consensus"] is None


def test_mcnemar():
    assert mcnemar_exact(0, 0) == 1.0
    assert mcnemar_exact(10, 0) < 0.01
    assert mcnemar_exact(5, 5) == 1.0


def test_score_items_end_to_end():
    readers = ["a", "b", "c"]
    items = [
        {"id": "1", "truth": "राम", "preds": {"a": "राम", "b": "राम", "c": "रास"}},
        {"id": "2", "truth": "सीता", "preds": {"a": "सीता", "b": "गीता", "c": None}},
        {"id": "3", "truth": "वन", "preds": {"a": "वन", "b": "वन", "c": "वन"}},
    ]
    s = score_items(items, readers, best_reader="a")
    assert s["n"] == 3
    assert s["readers"]["a"]["word_accuracy"]["rate"] == 1.0
    assert s["consensus"]["accepted"] == 2 and s["consensus"]["selective_accuracy"]["rate"] == 1.0
    assert s["by_level"]["agree"] == {"items": 1, "decided": 1, "correct": 1}
    assert s["fallback"]["word_accuracy"]["rate"] == 1.0 and s["fallback"]["flagged_for_review"] == 1
    assert s["oracle_any_reader"]["rate"] == 1.0
    assert s["curve"][0]["accepted"] == 2


def test_wilson_interval_is_not_degenerate_at_the_extremes():
    lo, hi = wilson(5, 5)
    assert 0.55 < lo < 0.6 and hi == 1.0
    lo, hi = wilson(0, 398)
    assert lo == 0.0 and 0 < hi < 0.02
    assert wilson(0, 0) is None
