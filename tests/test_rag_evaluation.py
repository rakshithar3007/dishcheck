from __future__ import annotations

from fastapi.testclient import TestClient

from backend.app import app
from backend.database import SessionLocal
from backend.services.knowledge_builder import build_completeness_report, enrich_and_sync_knowledge

RAG_EVAL_DATASET = [
    ("ingredients", "What are the ingredients in Butter Paneer?", "Paneer Butter Masala", True),
    ("taste", "What does Chilled Saffron Phirni taste like?", "Chilled Saffron Phirni", True),
    ("spice", "Is Hyderabadi Chicken Dum Biryani spicy?", "Hyderabadi Chicken Dum Biryani", True),
    ("dietary", "Is Warm Belgian Dark Chocolate Brownie suitable for vegetarians?", "Warm Belgian Dark Chocolate Brownie", True),
    ("allergens", "Does Ajwain-Charred Paneer Tikka contain dairy?", "Ajwain-Charred Paneer Tikka", True),
    ("preparation", "How is 24-Hour Dal Makhani prepared?", "24-Hour Dal Makhani", True),
    ("reviews", "What do customers think about Hyderabadi Chicken Dum Biryani?", "Hyderabadi Chicken Dum Biryani", True),
    ("portion", "What is the portion size of Hyderabadi Chicken Dum Biryani?", "Hyderabadi Chicken Dum Biryani", True),
    ("budget", "Show dishes below ₹200.", None, True),
    ("missing_nutrition", "Which dish has more protein?", None, False),
    ("missing_dish", "Tell me about Ghee Khara Pongal", None, False),
]


def test_knowledge_completeness_and_evidence_coverage():
    db = SessionLocal()
    try:
        enrich_and_sync_knowledge(db, "mr-biriyaniwala")
        report = build_completeness_report(db, "mr-biriyaniwala")
        assert report["total_menu_dishes"] >= 60
        assert report["vegetarian_dishes"] >= 25
        assert report["non_vegetarian_and_egg_dishes"] >= 20
        assert report["dessert_dishes"] >= 15
        assert report["dishes_with_complete_ingredients"] == report["total_menu_dishes"]
        assert report["dishes_with_missing_ingredients"] == 0
        assert report["dishes_with_nutritional_info"] == 0  # No fabricated nutrition!
        assert report["total_evidence_documents"] >= report["total_menu_dishes"] * 11
    finally:
        db.close()


def test_rag_evaluation_dataset():
    with TestClient(app) as client:
        for cat, question, expected_dish, expects_dish_match in RAG_EVAL_DATASET:
            r = client.post(
                "/api/v1/assistant/query",
                json={"restaurant_slug": "mr-biriyaniwala", "question": question},
            )
            assert r.status_code == 200, f"Failed HTTP on {cat}: {question}"
            data = r.json()
            assert data["answer"], f"Empty answer on {cat}"
            dishes = (data.get("structured") or {}).get("dishes") or []
            if expects_dish_match:
                assert len(dishes) >= 1, f"Expected dishes for {cat}: {question}"
                if expected_dish:
                    assert dishes[0]["name"] == expected_dish, f"Expected {expected_dish}, got {dishes[0]['name']}"
            else:
                assert dishes == [], f"Should not fabricate dishes for {cat}: {question}"
                assert "not enough information" in data["answer"].lower() or "unavailable" in data["answer"].lower()
