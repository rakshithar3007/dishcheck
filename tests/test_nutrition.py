"""Comprehensive tests for Ingredient-Based Nutrition Calculation, Unit Conversions, Filters, AI Waiter, Cart & RBAC."""
from __future__ import annotations

from fastapi.testclient import TestClient

from backend.app import app
from backend.auth import create_access_token
from backend.database import Base, SessionLocal, engine, ensure_schema_extensions
from backend.models import AdminUser, Dish, IngredientNutrition
from backend.seed import seed_database
from backend.services.nutrition_service import resolve_quantity_to_grams


def _admin_headers(db) -> dict[str, str]:
    user = db.query(AdminUser).first()
    if not user:
        seed_database(db)
        user = db.query(AdminUser).first()
    return {"Authorization": f"Bearer {create_access_token(user)}"}


def test_unit_density_and_piece_conversions():
    Base.metadata.create_all(bind=engine)
    ensure_schema_extensions(engine)
    db = SessionLocal()
    seed_database(db)

    oil = db.query(IngredientNutrition).filter(IngredientNutrition.name.ilike("%Cooking Oil%")).first()
    # 10 ml oil * 0.91 g/ml = 9.10 g (not 10 g!)
    g_oil, err_oil = resolve_quantity_to_grams(10, "ml", oil)
    assert err_oil is None and float(g_oil) == 9.10

    # Unknown piece weight returns None + reason instead of fabricating
    g_unk, err_unk = resolve_quantity_to_grams(2, "piece", oil)
    assert g_unk is None and err_unk == "missing_piece_weight"
    db.close()


def test_admin_ingredient_calculation_recalc_and_rbac():
    Base.metadata.create_all(bind=engine)
    ensure_schema_extensions(engine)
    db = SessionLocal()
    seed_database(db)
    headers = _admin_headers(db)
    c = TestClient(app)

    # Unauthorized request blocked
    assert c.post("/api/admin/nutrition/ingredients", json={"name": "Hack"}).status_code == 401

    # Add custom ingredient with missing nutrition -> stays None (never 0)
    r_ing = c.post(
        "/api/admin/nutrition/ingredients",
        json={"name": "Custom Saffron Broth", "calories_kcal": 40.0, "protein_g": 2.0, "verification_status": "estimated"},
        headers=headers,
    )
    assert r_ing.status_code == 200
    ing_id = r_ing.json()["id"]

    # Calculate nutrition for a dish with 2 servings
    dish = db.query(Dish).filter(Dish.id == "crispy-corn-pepper").first()
    assert c.put(
        f"/api/admin/nutrition/dishes/{dish.id}/ingredients",
        json={"items": [{"ingredient_name": "Sweet Corn", "quantity": 200, "unit": "g"}, {"ingredient_name": "Custom Saffron Broth", "quantity": 100, "unit": "g"}]},
        headers=headers,
    ).status_code == 200
    r_calc = c.post(
        f"/api/admin/nutrition/dishes/{dish.id}/calculate",
        json={"servings": 2, "serving_size_label": "1 bowl", "force_overwrite_verified": True},
        headers=headers,
    )
    assert r_calc.status_code == 200
    # Total calories = 200/100*86 + 100/100*40 = 212; per serving (2 servings) = 106 kcal
    assert r_calc.json()["per_serving"]["calories_kcal"] == 106.0

    # Update ingredient -> affected dish recalculates automatically
    r_upd = c.patch(
        f"/api/admin/nutrition/ingredients/{ing_id}",
        json={"calories_kcal": 80.0},
        headers=headers,
    )
    assert r_upd.status_code == 200
    assert dish.id in r_upd.json()["recalculated_dishes"]
    r_after = c.get(f"/api/v1/nutrition/dishes/{dish.id}")
    assert r_after.json()["per_serving"]["calories_kcal"] == 126.0

    # Cleanup custom ingredient
    db.query(IngredientNutrition).filter(IngredientNutrition.id == ing_id).delete()
    db.commit()
    db.close()


def test_filters_ai_waiter_whatif_and_cart_summary():
    Base.metadata.create_all(bind=engine)
    ensure_schema_extensions(engine)
    db = SessionLocal()
    seed_database(db)
    db.close()
    c = TestClient(app)

    # Multi-condition PostgreSQL nutrition filter
    r_f = c.get("/api/v1/nutrition/filter?protein=high&max_calories_kcal=600&is_veg=true")
    assert r_f.status_code == 200
    names = [x["name"] for x in r_f.json()["items"]]
    assert "Ajwain-Charred Paneer Tikka" in names

    # AI waiter numerical nutrition + contribution + under-kcal filter
    r_ai1 = c.post("/api/agent/chat", json={"restaurant_slug": "mr-biriyaniwala", "message": "How much protein does Paneer Tikka contain?"})
    assert r_ai1.status_code == 200
    assert "30.8 g protein" in r_ai1.json()["answer"]

    r_ai2 = c.post("/api/agent/chat", json={"restaurant_slug": "mr-biriyaniwala", "message": "Why is Paneer Tikka high in protein?"})
    assert r_ai2.status_code == 200
    assert "Paneer" in r_ai2.json()["answer"]

    r_ai3 = c.post("/api/agent/chat", json={"restaurant_slug": "mr-biriyaniwala", "message": "Show me dishes under 500 kcal"})
    assert r_ai3.status_code == 200
    assert "kcal" in r_ai3.json()["answer"]

    # Hypothetical modification (without butter on Old Delhi Butter Chicken)
    r_sim = c.post("/api/v1/nutrition/simulate", json={"dish_id": "old-delhi-butter-chicken", "remove_ingredients": ["Butter"]})
    assert r_sim.status_code == 200
    r_orig = c.get("/api/v1/nutrition/dishes/old-delhi-butter-chicken")
    assert r_sim.json()["per_serving"]["calories_kcal"] < r_orig.json()["per_serving"]["calories_kcal"]

    # Cart summary (complete + incomplete warning)
    r_cart = c.post(
        "/api/v1/nutrition/cart-summary",
        json={"items": [{"dish_id": "ajwain-paneer-tikka", "quantity": 2}, {"dish_id": "nonexistent-or-uncalculated", "quantity": 1}]},
    )
    assert r_cart.status_code == 200
    assert r_cart.json()["is_complete"] is False
    assert r_cart.json()["totals"]["calories_kcal"] == round(556.59 * 2, 2)
