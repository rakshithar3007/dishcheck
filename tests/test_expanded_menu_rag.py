from __future__ import annotations

from fastapi.testclient import TestClient

from backend.app import app
from backend.database import SessionLocal
from backend.models import Category, Dish
from backend.seed import seed_database


def test_expanded_menu_idempotent_seeding_and_counts():
    db = SessionLocal()
    try:
        seed_database(db)
        before_count = db.query(Dish).filter(Dish.restaurant_id == "mr-biriyaniwala", Dish.is_archived.is_(False)).count()
        seed_database(db)
        after_count = db.query(Dish).filter(Dish.restaurant_id == "mr-biriyaniwala", Dish.is_archived.is_(False)).count()
        assert before_count == after_count
        assert after_count >= 60

        cats = {c.id: c.name for c in db.query(Category).filter(Category.restaurant_id == "mr-biriyaniwala").all()}
        dishes = db.query(Dish).filter(Dish.restaurant_id == "mr-biriyaniwala", Dish.is_archived.is_(False)).all()
        veg_savory = sum(
            1 for d in dishes
            if d.is_veg and "dessert" not in cats.get(d.category_id, "").lower() and d.id != "alphonso-mango-lassi"
        )
        non_veg = sum(1 for d in dishes if not d.is_veg)
        desserts = sum(
            1 for d in dishes
            if "dessert" in cats.get(d.category_id, "").lower() and d.id != "alphonso-mango-lassi"
        )
        assert veg_savory >= 25
        assert non_veg >= 20
        assert desserts >= 15
    finally:
        db.close()


def test_expanded_rag_queries():
    with TestClient(app) as client:
        # 1. Vegetarian options
        r1 = client.post("/api/v1/assistant/query", json={"restaurant_slug": "mr-biriyaniwala", "question": "Which dishes are vegetarian?"})
        assert r1.status_code == 200
        d1 = r1.json()["structured"]["dishes"]
        assert len(d1) >= 25
        assert all(d["diet_label"] == "Vegetarian" for d in d1)

        # 2. Non-vegetarian starters
        r2 = client.post("/api/v1/assistant/query", json={"restaurant_slug": "mr-biriyaniwala", "question": "Show me non-vegetarian starters."})
        assert r2.status_code == 200
        d2 = r2.json()["structured"]["dishes"]
        assert len(d2) >= 2
        assert all(d["diet_label"] == "Non-Vegetarian" for d in d2)

        # 3. Desserts available
        r3 = client.post("/api/v1/assistant/query", json={"restaurant_slug": "mr-biriyaniwala", "question": "What desserts are available?"})
        assert r3.status_code == 200
        d3 = r3.json()["structured"]["dishes"]
        assert len(d3) >= 15

        # 4. Mild dishes
        r4 = client.post("/api/v1/assistant/query", json={"restaurant_slug": "mr-biriyaniwala", "question": "Which dishes are mild?"})
        assert r4.status_code == 200
        d4 = r4.json()["structured"]["dishes"]
        assert len(d4) >= 5
        assert all(d["spice_level"].lower() in ("mild", "mild-medium") for d in d4)

        # 5. Price filter below 250
        r5 = client.post("/api/v1/assistant/query", json={"restaurant_slug": "mr-biriyaniwala", "question": "Show dishes below ₹250."})
        assert r5.status_code == 200
        d5 = r5.json()["structured"]["dishes"]
        assert len(d5) >= 5
        assert all(float(d["price_text"].replace("₹", "").strip()) <= 250.0 for d in d5)

        # 6. Unavailable dishes
        r6 = client.post("/api/v1/assistant/query", json={"restaurant_slug": "mr-biriyaniwala", "question": "Which dishes are currently unavailable?"})
        assert r6.status_code == 200
        d6 = r6.json()["structured"]["dishes"]
        assert len(d6) >= 1
        assert all(d["available"] is False for d in d6)

        # 7. Chicken dishes
        r7 = client.post("/api/v1/assistant/query", json={"restaurant_slug": "mr-biriyaniwala", "question": "Which chicken dishes are available?"})
        assert r7.status_code == 200
        d7 = r7.json()["structured"]["dishes"]
        assert len(d7) >= 4
        assert all(d["diet_label"] == "Non-Vegetarian" for d in d7)

        # 8. Vegetarian with good reviews
        r8 = client.post("/api/v1/assistant/query", json={"restaurant_slug": "mr-biriyaniwala", "question": "Suggest a vegetarian dish with good reviews."})
        assert r8.status_code == 200
        d8 = r8.json()["structured"]["dishes"]
        assert len(d8) >= 1
        assert all(d["diet_label"] == "Vegetarian" for d in d8)
