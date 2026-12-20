from __future__ import annotations

from fastapi.testclient import TestClient

from backend.agents.agent_tools import (
    add_to_cart_tool,
    evaluate_dish_allergen_safety,
    filter_by_budget_and_diet_tool,
    get_cart_tool,
    menu_search_tool,
    resolve_snapshot,
    update_cart_tool,
)
from backend.agents.autonomous_waiter import extract_meal_constraints, run_autonomous_waiter
from backend.agents.smart_dining_orchestrator import get_or_create_session
from backend.app import app
from backend.database import SessionLocal
from backend.models import Dish


def test_menu_search_and_availability_exclusion():
    db = SessionLocal()
    try:
        snap = resolve_snapshot(db, "mr-biriyaniwala")
        assert snap is not None
        res = menu_search_tool(db, snap, available_only=True)
        assert res["count"] >= 50
        assert all(d["available"] is True for d in res["dishes"])
    finally:
        db.close()


def test_strict_dietary_and_allergen_safety_disclosures():
    db = SessionLocal()
    try:
        snap = resolve_snapshot(db, "mr-biriyaniwala")
        assert snap is not None
        filtered = filter_by_budget_and_diet_tool(
            db,
            snap,
            food_preference="vegetarian",
            allergy_restrictions=["nuts"],
            spice_preference="mild",
        )
        assert filtered["count"] > 0
        assert all(snap["dish_map"][d["id"]].is_veg is True for d in filtered["dishes"])
        # Verify allergen evaluator distinguishes unknown allergen & cross-contamination
        sample_dish: Dish = snap["dish_map"][filtered["dishes"][0]["id"]]
        safety = evaluate_dish_allergen_safety(sample_dish, ["nuts"])
        assert "verified_present" in safety
        assert "verified_absent" in safety
        assert "unknown_allergen_info" in safety
        assert "unknown_cross_contamination" in safety
        assert safety["unknown_cross_contamination"] is True
    finally:
        db.close()


def test_autonomous_meal_planning_budget_and_confirmation_gate():
    db = SessionLocal()
    try:
        # Tight budget with nut-free constraint must never silently exceed ₹900
        tight_900 = run_autonomous_waiter(
            db=db,
            restaurant_id_or_slug="mr-biriyaniwala",
            message="Build a mild, nut-free dinner for 2 under ₹900 with a starter, main course and drinks.",
        )
        assert tight_900["intent"] == "plan_meal"
        if tight_900["proposed_meal"] is not None:
            assert tight_900["proposed_meal"]["total_amount"] <= 900.0
        else:
            assert "exceeds" in tight_900["answer"].lower() or "budget" in tight_900["answer"].lower()
        assert tight_900["cart"]["items"] == []

        # Full 3-course nut-free dinner within ₹1100
        res = run_autonomous_waiter(
            db=db,
            restaurant_id_or_slug="mr-biriyaniwala",
            message="Build a mild, nut-free dinner for 2 under ₹1100 with a starter, main course and drinks.",
        )
        assert res["intent"] == "plan_meal"
        assert res["requires_confirmation"] is True
        plan = res["proposed_meal"]
        assert plan is not None
        assert plan["people"] == 2
        assert plan["total_amount"] <= 1100.0
        slots = {it["slot"] for it in plan["items"]}
        assert {"starter", "main_course", "drinks"}.issubset(slots)
        # Drinks quantity should reflect 2 guests
        drink_item = next(it for it in plan["items"] if it["slot"] == "drinks")
        assert drink_item["quantity"] == 2
        # Cart MUST remain empty before explicit confirmation
        assert res["cart"]["items"] == []

        # Follow-up modification: remove drinks, verify total recalculation
        mod_res = run_autonomous_waiter(
            db=db,
            restaurant_id_or_slug="mr-biriyaniwala",
            message="Remove the drinks.",
            session_id=res["session_id"],
        )
        assert mod_res["intent"] == "modify_meal"
        mod_slots = {it["slot"] for it in mod_res["proposed_meal"]["items"]}
        assert "drinks" not in mod_slots
        assert mod_res["proposed_meal"]["total_amount"] < plan["total_amount"]
        assert mod_res["cart"]["items"] == []

        # Impossible budget must explain without silently exceeding
        tight_res = run_autonomous_waiter(
            db=db,
            restaurant_id_or_slug="mr-biriyaniwala",
            message="Build a dinner for 2 under ₹50 with a starter, main course and drinks.",
        )
        assert "exceeds" in tight_res["answer"].lower() or "budget" in tight_res["answer"].lower()
    finally:
        db.close()


def test_cart_persistence_idempotency_and_modifications():
    db = SessionLocal()
    try:
        sess, snap = get_or_create_session(db, None, "mr-biriyaniwala")
        first_dish_id = snap["dishes"][0].id
        second_dish_id = snap["dishes"][1].id

        # Unconfirmed add_to_cart must refuse
        unconf = add_to_cart_tool(db, snap, sess, [{"dish_id": first_dish_id, "quantity": 1}], confirmed=False)
        assert unconf["added"] is False
        assert unconf["requires_confirmation"] is True

        # Confirmed add_to_cart with idempotency_key
        conf1 = add_to_cart_tool(
            db, snap, sess, [{"dish_id": first_dish_id, "quantity": 1}], confirmed=True, idempotency_key="idem-test-1"
        )
        assert conf1["added"] is True
        assert len(conf1["items"]) == 1

        # Replay with same idempotency_key must not duplicate
        conf_replay = add_to_cart_tool(
            db, snap, sess, [{"dish_id": first_dish_id, "quantity": 1}], confirmed=True, idempotency_key="idem-test-1"
        )
        assert conf_replay["idempotent_replay"] is True
        assert conf_replay["items"][0]["quantity"] == 1

        # Adding another item preserves existing cart items
        conf2 = add_to_cart_tool(
            db, snap, sess, [{"dish_id": second_dish_id, "quantity": 2}], confirmed=True, idempotency_key="idem-test-2"
        )
        assert len(conf2["items"]) == 2

        # Update cart recalculates total
        upd = update_cart_tool(db, snap, sess, action="remove", dish_id=first_dish_id, confirmed=True)
        assert upd["updated"] is True
        assert len(upd["items"]) == 1
        assert upd["total_amount"] > 0
    finally:
        db.close()


def test_agent_api_endpoints_end_to_end():
    client = TestClient(app)
    r_plan = client.post(
        "/api/agent/dining",
        json={
            "restaurant_slug": "mr-biriyaniwala",
            "message": "Build a mild vegetarian dinner for 2 under ₹900 with a starter, main course and drinks.",
        },
    )
    assert r_plan.status_code == 200
    data = r_plan.json()
    sid = data["session_id"]
    assert data["proposed_meal"] is not None
    assert data["cart"]["items"] == []

    r_mod = client.post(
        "/api/agent/modify-meal",
        json={
            "restaurant_slug": "mr-biriyaniwala",
            "session_id": sid,
            "message": "Replace the starter with something cheaper.",
        },
    )
    assert r_mod.status_code == 200

    r_conf = client.post(
        "/api/agent/confirm-meal",
        json={
            "restaurant_slug": "mr-biriyaniwala",
            "session_id": sid,
            "idempotency_key": f"e2e-{sid}",
        },
    )
    assert r_conf.status_code == 200
    conf_data = r_conf.json()
    assert conf_data["added"] is True
    assert len(conf_data["cart"]["items"]) >= 2

    r_sess = client.get(f"/api/agent/session/{sid}?restaurant_slug=mr-biriyaniwala")
    assert r_sess.status_code == 200
    assert len(r_sess.json()["cart"]["items"]) >= 2

    r_sync = client.post(
        "/api/agent/session/sync",
        json={
            "restaurant_slug": "mr-biriyaniwala",
            "session_id": sid,
            "items": [{"dish_id": "crispy-corn-pepper", "quantity": 2}],
            "order_ids": ["DC-NONEXISTENT"],
        },
    )
    assert r_sync.status_code == 200
    assert r_sync.json()["cart"]["items"][0]["quantity"] == 2

    r_status = client.post(
        "/api/agent/dining",
        json={
            "restaurant_slug": "mr-biriyaniwala",
            "session_id": sid,
            "message": "Where is my order?",
        },
    )
    assert r_status.status_code == 200
    assert r_status.json()["intent"] == "order_status"


def test_time_aware_4pm_afternoon_vs_8pm_dinner():
    """Frozen-clock tests: 4 PM yields afternoon snacks/drinks/dessert; 8 PM yields multi-course dinner; explicit overrides."""
    from datetime import datetime
    from zoneinfo import ZoneInfo

    from backend.agents.autonomous_waiter import run_autonomous_waiter
    from backend.database import SessionLocal

    db_session = SessionLocal()
    try:
        ist = ZoneInfo("Asia/Kolkata")
        t_4pm = datetime(2026, 12, 19, 16, 0, tzinfo=ist)
        t_8pm = datetime(2026, 12, 19, 20, 0, tzinfo=ist)

        # 1. 4 PM request without explicit meal type -> afternoon (no main_course)
        res_4pm = run_autonomous_waiter(
            db_session,
            "mr-biriyaniwala",
            "Suggest something vegetarian and nut-free under ₹800",
            current_time=t_4pm,
        )
        assert res_4pm["requires_confirmation"] is True
        assert res_4pm["cart"]["items"] == []
        pm_4pm = res_4pm["proposed_meal"]
        assert pm_4pm is not None
        assert pm_4pm["constraints"]["meal_type"] == "afternoon"
        assert pm_4pm["constraints"]["meal_type_assumed"] is True
        assert pm_4pm["total_amount"] <= 800
        assert all(it["is_veg"] for it in pm_4pm["items"])
        assert all(it["slot"] != "main_course" for it in pm_4pm["items"])

        # 2. 8 PM request without explicit meal type -> multi-course dinner
        res_8pm = run_autonomous_waiter(
            db_session,
            "mr-biriyaniwala",
            "Build me a vegetarian nut-free meal for 2 under ₹1200",
            current_time=t_8pm,
        )
        assert res_8pm["requires_confirmation"] is True
        assert res_8pm["cart"]["items"] == []
        pm_8pm = res_8pm["proposed_meal"]
        assert pm_8pm is not None
        assert pm_8pm["constraints"]["meal_type"] == "dinner"
        assert pm_8pm["constraints"]["meal_type_assumed"] is True
        assert pm_8pm["total_amount"] <= 1200
        assert all(it["is_veg"] for it in pm_8pm["items"])
        assert len(pm_8pm["items"]) >= 2

        # 3. Explicit "dinner" at 4 PM overrides the current time
        res_override = run_autonomous_waiter(
            db_session,
            "mr-biriyaniwala",
            "Build me a dinner for 2",
            current_time=t_4pm,
        )
        pm_ov = res_override["proposed_meal"]
        assert pm_ov is not None
        assert pm_ov["constraints"]["meal_type"] == "dinner"
        assert pm_ov["constraints"]["meal_type_assumed"] is False
        assert res_override["cart"]["items"] == []
    finally:
        db_session.close()
