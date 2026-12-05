"""AI-32: bake-off metrics (pure, offline). The bake-off run itself needs a key."""

from scripts.embed_bakeoff import corpus, mrr, normalize, rank_by_cosine, recall_at_k


def test_recall_matches_ai27_definition():
    assert recall_at_k(["a", "b", "c", "d"], ["a", "d"], k=3) == 0.5
    assert recall_at_k(["x"], ["a"], k=3) == 0.0


def test_mrr_is_reciprocal_rank_of_first_hit():
    assert mrr(["x", "a", "b"], ["a", "b"]) == 0.5
    assert mrr(["x", "y"], ["a"]) == 0.0


def test_rank_by_cosine_orders_and_normalizes():
    docs = {"far": normalize([0.0, 1.0]), "near": normalize([5.0, 1.0])}
    ranked = rank_by_cosine(normalize([1.0, 0.0]), docs)
    assert [k for k, _ in ranked] == ["near", "far"]


def test_corpus_uses_typed_fields_only():
    docs = corpus()
    assert "merchant_a:A-101" in docs
    assert "ბატარეა" not in " ".join(docs.values())  # description words never enter the corpus
