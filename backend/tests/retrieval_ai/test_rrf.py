"""AI-34: reciprocal rank fusion and extra-candidate selection (pure)."""

from daraji_backend.retrieval.hybrid import pick_extras, rrf

A, B, C, D = ("m", "A"), ("m", "B"), ("m", "C"), ("n", "D")


def test_item_in_two_lists_beats_first_in_one():
    assert rrf([[A, B], [B, C]])[0] == B


def test_scores_follow_the_formula_and_ties_keep_first_appearance():
    # A: 1/51 + 1/53, B: 1/52 + 1/51, C: 1/53 + 1/52 -> B > A > C (B: rank1+rank2 beats A: rank1+rank3)
    assert rrf([[A, B, C], [B, C, A]]) == [B, A, C]
    assert rrf([[A], [B]]) == [A, B]  # equal score: first appearance wins


def test_empty_and_duplicate_input():
    assert rrf([]) == []
    assert rrf([[A], []]) == [A]
    assert rrf([[A, A, B]]) == [A, B]  # a duplicate in one list counts once


def test_pick_extras_skips_lexical_and_caps_per_merchant():
    fused = [A, B, C, D, ("m", "E")]
    assert pick_extras(fused, lexical=[A], per_merchant=2) == [B, C, D]
