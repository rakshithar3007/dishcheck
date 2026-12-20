from __future__ import annotations

from backend.database import Base, SessionLocal, engine
from backend.models import Dish, DishEvidence
from backend.schemas import DishCreate, DishUpdate, NutritionInfoInput
from backend.seed import seed_database
from backend.services.knowledge_builder import (
    classify_nutrition_levels,
    enrich_and_sync_knowledge,
    format_nutrition_evidence,
    normalize_nutrition_info,
)


def test_classify_nutrition_levels_boundaries_and_decimals():
    assert classify_nutrition_levels(250.0, 9.9, 5.0, 0.6) == {
        "calories": "Low",
        "protein": "Low",
        "sugar": "Low",
        "salt": "Low",
    }
    assert classify_nutrition_levels(250.01, 10.0, 5.01, 0.61) == {
        "calories": "Medium",
        "protein": "Medium",
        "sugar": "Medium",
        "salt": "Medium",
    }
    assert classify_nutrition_levels(550.0, 20.0, 15.0, 1.5) == {
        "calories": "Medium",
        "protein": "Medium",
        "sugar": "Medium",
        "salt": "Medium",
    }
    assert classify_nutrition_levels(550.1, 20.1, 15.1, 1.51) == {
        "calories": "High",
        "protein": "High",
        "sugar": "High",
        "salt": "High",
    }


def test_classify_nutrition_levels_missing_values_stay_none():
    assert classify_nutrition_levels(None, None, None, None) == {
        "calories": None,
        "protein": None,
        "sugar": None,
        "salt": None,
    }
    assert classify_nutrition_levels(320.0, 22.5, None, None) == {
        "calories": "Medium",
        "protein": "High",
        "sugar": None,
        "salt": None,
    }


def test_normalize_nutrition_info_partial_empty_and_provenance():
    assert normalize_nutrition_info(None) is None
    assert normalize_nutrition_info({}) is None
    assert normalize_nutrition_info(
        {"calories_kcal": None, "protein_g": None, "sugar_g": None, "salt_g": None}
    ) is None

    partial = normalize_nutrition_info(
        {
            "calories_kcal": 410,
            "protein_g": 24.5,
            "sugar_g": None,
            "salt_g": None,
            "serving_size": "1 bowl (~350g)",
            "source": "admin_entered",
            "verification_status": "lab_verified",  # must NOT auto-trust admin as lab_verified
        }
    )
    assert partial is not None
    assert partial["calories_kcal"] == 410.0
    assert partial["protein_g"] == 24.5
    assert partial["sugar_g"] is None
    assert partial["salt_g"] is None
    assert partial["levels"] == {
        "calories": "Medium",
        "protein": "High",
        "sugar": None,
        "salt": None,
    }
    assert partial["verification_status"] == "restaurant_reported_unverified"


def test_format_nutrition_evidence_handles_missing_and_partial():
    txt_none, verif_none = format_nutrition_evidence("Test Dish", None)
    assert "not available" in txt_none.lower()
    assert verif_none == "unknown"

    partial = normalize_nutrition_info({"calories_kcal": 200, "protein_g": 12.0})
    txt_part, verif_part = format_nutrition_evidence("Test Dish", partial)
    assert "200.0 kcal (Low)" in txt_part
    assert "12.0 g (Medium)" in txt_part
    assert "Sugar: N/A" in txt_part
    assert "Salt: N/A" in txt_part
    assert verif_part == "restaurant_reported_unverified"


def test_schemas_accept_partial_nutrition_info():
    n = NutritionInfoInput(calories_kcal=300, protein_g=15.0)
    d_create = DishCreate(name="Test", category_id="cat1", price="100.00", nutrition_info=n)
    d_update = DishUpdate(nutrition_info=n)
    assert d_create.nutrition_info.sugar_g is None
    assert d_update.nutrition_info.salt_g is None


def test_enrich_and_sync_knowledge_preserves_existing_nutrition_info():
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    dish = None
    original_km = None
    try:
        seed_database(db)
        dish = db.query(Dish).filter(Dish.restaurant_id == "mr-biriyaniwala", Dish.is_archived.is_(False)).first()
        assert dish is not None
        original_km = dict(dish.knowledge_meta or {})
        km = dict(original_km)
        km["nutrition_info"] = normalize_nutrition_info(
            {"calories_kcal": 480, "protein_g": 26.0, "sugar_g": 4.2, "salt_g": 1.4}
        )
        dish.knowledge_meta = km
        db.commit()

        enrich_and_sync_knowledge(db, "mr-biriyaniwala")
        db.refresh(dish)
        preserved = (dish.knowledge_meta or {}).get("nutrition_info")
        assert preserved is not None
        assert preserved["calories_kcal"] == 480.0
        assert preserved["protein_g"] == 26.0
        assert preserved["levels"]["protein"] == "High"

        ev = (
            db.query(DishEvidence)
            .filter(DishEvidence.dish_id == dish.id, DishEvidence.evidence_category == "nutrition_info")
            .first()
        )
        assert ev is not None
        assert "480.0 kcal (Medium)" in ev.content
        assert ev.verification_status == "restaurant_reported_unverified"
    finally:
        if dish is not None and original_km is not None:
            dish.knowledge_meta = original_km
            db.commit()
            enrich_and_sync_knowledge(db, "mr-biriyaniwala")
        db.close()
