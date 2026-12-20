from __future__ import annotations

from pathlib import Path
import tempfile

from fastapi.testclient import TestClient
import pytest

from backend.app import app
from backend.database import Base, SessionLocal, engine
from backend.models import Dish
from backend.seed import seed_database
from backend.services.rag_service import answer_question
from scripts.maintenance.import_nutrition_csv import import_nutrition_csv


def test_importer_dry_run_apply_idempotency_and_api_and_rag():
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        seed_database(db)
        csv_path = Path("dish_nutrition_dataset_completed.csv")

        # 1. Dry-run: must not write to DB
        dry = import_nutrition_csv(db, csv_path, apply=False)
        assert dry["mode"] == "dry_run"
        assert dry["total_rows"] == 61
        assert dry["populated_rows"] == 61
        assert dry["blank_rows"] == 0
        assert dry["updated_dishes"] == 0

        # 2. Apply: must update 61 dishes, preserve other knowledge_meta keys
        applied = import_nutrition_csv(db, csv_path, apply=True)
        assert applied["mode"] == "apply"
        assert applied["updated_dishes"] == 61

        biryani = db.query(Dish).filter(Dish.id == "hyderabadi-chicken-dum-biryani").first()
        assert biryani is not None
        km = biryani.knowledge_meta or {}
        assert km.get("cuisine")  # existing knowledge_meta preserved
        nut = km.get("nutrition_info")
        assert nut is not None
        assert nut["data_status"] == "simulated_demo"
        assert nut["verification_status"] == "simulated_demo"
        assert nut["calories_kcal"] == 743.0
        assert nut["protein_g"] == 40.1

        # 3. Idempotency: second apply updates 0 dishes
        applied2 = import_nutrition_csv(db, csv_path, apply=True)
        assert applied2["updated_dishes"] == 0

        # 4. RAG single-dish & comparison queries with simulated caveat
        res_single = answer_question(
            db=db,
            restaurant_id="mr-biriyaniwala",
            restaurant_slug="mr-biriyaniwala",
            restaurant_name=None,
            selected_dish=None,
            question="How many calories and protein does Hyderabadi Chicken Dum Biryani have?",
        )
        assert "743.0 kcal" in res_single["answer"]
        assert "simulated demo data" in res_single["answer"].lower()

        res_cmp = answer_question(
            db=db,
            restaurant_id="mr-biriyaniwala",
            restaurant_slug="mr-biriyaniwala",
            restaurant_name=None,
            selected_dish=None,
            question="Which dish has more protein?",
        )
        assert "simulated demo data" in res_cmp["answer"].lower()
        cmp_cards = (res_cmp.get("structured") or {}).get("dishes") or []
        assert len(cmp_cards) >= 2
        prots = [c["nutrition"]["protein_g"] for c in cmp_cards]
        assert prots == sorted(prots, reverse=True)

        # 4b. Two-dish comparison with minor spelling variation ("kabab") and "and" for "&"
        res_two = answer_question(
            db=db,
            restaurant_id="mr-biriyaniwala",
            restaurant_slug="mr-biriyaniwala",
            restaurant_name=None,
            selected_dish=None,
            question="Compare the calories and protein of these two dishes: smoked chilli and garlic prawns and murgh malai kabab.",
        )
        assert "smoked chilli" in res_two["answer"].lower()
        assert "murgh malai kebab" in res_two["answer"].lower()
        assert "higher calories:" in res_two["answer"].lower()
        assert "higher protein:" in res_two["answer"].lower()
        assert "simulated demo data" in res_two["answer"].lower()
        two_cards = (res_two.get("structured") or {}).get("dishes") or []
        assert len(two_cards) == 2

        # 4c. Missing nutrition value in two-dish comparison is disclosed, never invented
        prawns = db.query(Dish).filter(Dish.id == "smoked-chilli-ghee-prawns").first()
        assert prawns is not None
        prawns_km = dict(prawns.knowledge_meta or {})
        prawns_km["nutrition_info"] = None
        prawns.knowledge_meta = prawns_km
        db.commit()
        res_missing = answer_question(
            db=db,
            restaurant_id="mr-biriyaniwala",
            restaurant_slug="mr-biriyaniwala",
            restaurant_name=None,
            selected_dish=None,
            question="Compare Smoked Chilli & Garlic Prawns and Murgh Malai Kebab calories and protein",
        )
        assert "not available" in res_missing["answer"].lower()
        assert "murgh malai kebab" in res_missing["answer"].lower()

        # 4d. Partial unique ("lassi") + ambiguous ("prawns") must ask for clarification, not rank menu
        res_ambig = answer_question(
            db=db,
            restaurant_id="mr-biriyaniwala",
            restaurant_slug="mr-biriyaniwala",
            restaurant_name=None,
            selected_dish=None,
            question="Compare the calories and protein of these two dishes: lassi and prawns",
        )
        assert "alphonso mango lassi" in res_ambig["answer"].lower()
        assert "classic mysore masala dosa" not in res_ambig["answer"].lower()
        assert "classic new york baked cheesecake" not in res_ambig["answer"].lower()
        assert "multiple dishes" in res_ambig["answer"].lower()
        assert "smoked chilli & garlic prawns" in res_ambig["answer"].lower()
        assert "malabar prawn roast" in res_ambig["answer"].lower()

        # 4e. Unmatched dish in comparison must ask for a valid menu dish
        res_unmatched = answer_question(
            db=db,
            restaurant_id="mr-biriyaniwala",
            restaurant_slug="mr-biriyaniwala",
            restaurant_name=None,
            selected_dish=None,
            question="Compare the calories and protein of these two dishes: lassi and pizza",
        )
        assert "did not match any dish" in res_unmatched["answer"].lower()

        # 4f. Follow-up selection after clarification ("alphonso and malabar prawn")
        res_followup = answer_question(
            db=db,
            restaurant_id="mr-biriyaniwala",
            restaurant_slug="mr-biriyaniwala",
            restaurant_name=None,
            selected_dish=None,
            question="alphonso and malabar prawn",
            conversation_history=[
                {"role": "user", "content": "Compare the calories and protein of these two dishes: lassi and prawns"},
                {"role": "assistant", "content": res_ambig["answer"]},
            ],
        )
        assert "alphonso mango lassi" in res_followup["answer"].lower()
        assert "malabar prawn roast" in res_followup["answer"].lower()
        assert "higher calories:" in res_followup["answer"].lower()
        assert "higher protein:" in res_followup["answer"].lower()
        assert "simulated demo data" in res_followup["answer"].lower()
        assert len((res_followup.get("structured") or {}).get("dishes") or []) == 2

        # 4g. Pronoun follow-up with selected_dish for all 4 nutrients
        for q_pronoun in (
            "Is it high in protein?",
            "How much sugar does it contain?",
            "Is it high in calories?",
            "Does it contain much salt?",
        ):
            res_p = answer_question(
                db=db,
                restaurant_id="mr-biriyaniwala",
                restaurant_slug="mr-biriyaniwala",
                restaurant_name=None,
                selected_dish={"id": "hyderabadi-chicken-dum-biryani", "name": "Hyderabadi Chicken Dum Biryani"},
                question=q_pronoun,
            )
            assert "hyderabadi chicken dum biryani" in res_p["answer"].lower()
            assert "743.0 kcal" in res_p["answer"]
            assert "simulated demo data" in res_p["answer"].lower()

        # 4h. Pronoun follow-ups WITHOUT selected_dish (using conversation_history only)
        for dish_name, followup_q, expected_sub in (
            ("Alphonso Mango Lassi", "Is it high in protein, and how much protein does it contain?", "7.2 g"),
            ("Malabar Prawn Roast", "Does it contain much salt, and how many grams of salt does it have?", "1.81 g"),
            ("Chilled Kesar Rasmalai", "Is it low in protein? Explain using its nutritional information.", "14.6 g"),
        ):
            r_init = answer_question(
                db=db,
                restaurant_id="mr-biriyaniwala",
                restaurant_slug="mr-biriyaniwala",
                restaurant_name=None,
                selected_dish=None,
                question=f"What are the calories, protein, sugar and salt content of {dish_name}?",
            )
            r_fu = answer_question(
                db=db,
                restaurant_id="mr-biriyaniwala",
                restaurant_slug="mr-biriyaniwala",
                restaurant_name=None,
                selected_dish=None,
                question=followup_q,
                conversation_history=[
                    {"role": "user", "content": f"What are the calories, protein, sugar and salt content of {dish_name}?"},
                    {"role": "assistant", "content": r_init["answer"]},
                ],
            )
            assert dish_name.lower() in r_fu["answer"].lower()
            assert expected_sub in r_fu["answer"]
            assert "simulated demo data" in r_fu["answer"].lower()

        # 4i. Explicit menu-wide ranking immediately after a dish-specific conversation
        r_rank_after = answer_question(
            db=db,
            restaurant_id="mr-biriyaniwala",
            restaurant_slug="mr-biriyaniwala",
            restaurant_name=None,
            selected_dish={"id": "chilled-kesar-rasmalai", "name": "Chilled Kesar Rasmalai"},
            question="Which dish has the highest protein in the menu?",
            conversation_history=[
                {"role": "user", "content": "What are the calories, protein, sugar and salt content of Chilled Kesar Rasmalai?"},
                {"role": "assistant", "content": "Chilled Kesar Rasmalai has 14.6 g protein."},
            ],
        )
        assert "dishes by protein:" in r_rank_after["answer"].lower()
        assert len((r_rank_after.get("structured") or {}).get("dishes") or []) >= 2
    finally:
        db.close()

    # 5. Public API exposes data_status and null for blank dishes
    with TestClient(app) as client:
        r = client.get("/api/v1/public/restaurants/mr-biriyaniwala/bootstrap")
        assert r.status_code == 200
        by_id = {d["id"]: d for d in r.json()["dishes"]}
        assert by_id["hyderabadi-chicken-dum-biryani"]["nutrition"]["data_status"] == "simulated_demo"


def test_importer_rejects_duplicates_unknown_ids_and_invalid_numbers():
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        seed_database(db)
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "bad.csv"
            # Duplicate ID
            p.write_text(
                "dish_id,calories_kcal,protein_g,sugar_g,salt_g\n"
                "hyderabadi-chicken-dum-biryani,100,10,1,1\n"
                "hyderabadi-chicken-dum-biryani,100,10,1,1\n",
                encoding="utf-8",
            )
            with pytest.raises(ValueError, match="Duplicate"):
                import_nutrition_csv(db, p, apply=False)

            # Unknown ID
            p.write_text(
                "dish_id,calories_kcal,protein_g,sugar_g,salt_g\n"
                "nonexistent-dish-id,100,10,1,1\n",
                encoding="utf-8",
            )
            with pytest.raises(ValueError, match="Unknown"):
                import_nutrition_csv(db, p, apply=False)

            # Invalid number
            p.write_text(
                "dish_id,calories_kcal,protein_g,sugar_g,salt_g\n"
                "hyderabadi-chicken-dum-biryani,abc,10,1,1\n",
                encoding="utf-8",
            )
            with pytest.raises(ValueError, match="Invalid numeric"):
                import_nutrition_csv(db, p, apply=False)
    finally:
        db.close()


def test_frontend_simulated_demo_wording_present():
    js = Path("frontend/js/core/main.js").read_text(encoding="utf-8")
    assert "Simulated demo data" in js
    assert "Simulated demo data from generic standard recipes" in js
    assert "These values are simulated for an academic demonstration." in js
