"""Phase 4 metadata-filtered, sentiment-balanced retrieval tests."""

from src.rag.retriever import DishCheckRetriever


def test_retrieval_returns_balanced_sentiments_and_dish_profile() -> None:
    """Verify dish_profile and Positive/Negative/Mixed reviews are retrieved."""
    retriever = DishCheckRetriever()
    res = retriever.retrieve(
        "How spicy is Hyderabadi Chicken Dum Biryani?",
        restaurant_id="REST001",
    )
    assert res.status == "matched"
    assert res.dish_id == "DISH001"
    assert res.dish_profile is not None
    assert "Not provided (null" in res.dish_profile["text"]
    assert len(res.reviews) == 8
    assert "Positive" in res.sentiment_breakdown
    assert "Negative" in res.sentiment_breakdown
    assert "Mixed" in res.sentiment_breakdown


def test_retrieval_no_match_for_unknown_restaurant_or_dish() -> None:
    """EC-007 / EC-010: Unknown restaurant_id or dish_id returns no_match."""
    retriever = DishCheckRetriever()

    res_rest = retriever.retrieve("How is the biryani?", restaurant_id="REST999")
    assert res_rest.status == "no_match"
    assert "Not enough information available" in res_rest.message
    assert res_rest.reviews == []

    res_dish = retriever.retrieve(
        "How is it?", restaurant_id="REST001", dish_id="DISH999"
    )
    assert res_dish.status == "no_match"
    assert "Not enough information available" in res_dish.message


def test_retrieval_no_match_below_similarity_threshold() -> None:
    """EC-020: Out-of-domain query below min_similarity returns no_match."""
    retriever = DishCheckRetriever(min_similarity=0.80)
    res = retriever.retrieve(
        "What is the capital of France in 1850?",
        restaurant_id="REST001",
    )
    assert res.status == "no_match"
    assert "Not enough information available" in res.message
