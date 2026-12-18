from __future__ import annotations

from fastapi.testclient import TestClient

from backend.app import app


def test_smart_dining_adaptive_flow_and_persistence():
    with TestClient(app) as client:
        # 1. Start session
        r_start = client.post("/api/smart-dining/start", json={"restaurant_slug": "mr-biriyaniwala", "channel": "text"})
        assert r_start.status_code == 200
        d_start = r_start.json()
        sid = d_start["session_id"]
        assert d_start["restaurant_id"] == "mr-biriyaniwala"
        assert "DishCheck" in d_start["answer"]
        assert d_start["next_question"]["key"] == "is_veg"

        # 2. First preference ("Vegetarian.") -> asks next missing question (spice_max)
        r_t1 = client.post(
            "/api/smart-dining/message",
            json={"restaurant_slug": "mr-biriyaniwala", "session_id": sid, "message": "Vegetarian."},
        )
        assert r_t1.status_code == 200
        d_t1 = r_t1.json()
        assert d_t1["preferences"]["is_veg"] is True
        assert d_t1["next_question"]["key"] == "spice_max"

        # 3. Second preference ("Mildly spicy.") -> recommends immediately
        r_t2 = client.post(
            "/api/smart-dining/message",
            json={"restaurant_slug": "mr-biriyaniwala", "session_id": sid, "message": "Mildly spicy."},
        )
        assert r_t2.status_code == 200
        d_t2 = r_t2.json()
        assert d_t2["stage"] == "recommending"
        dishes = d_t2["structured"]["dishes"]
        assert len(dishes) >= 1
        assert all(d["diet_label"] == "Vegetarian" for d in dishes)
        assert all(d["spice_level"].lower() in ("mild", "mild-medium") for d in dishes)
        assert all(d["available"] is True for d in dishes)

        # 4. Voice channel shares exact same persistent session_id
        r_voice = client.post(
            "/api/smart-dining/voice",
            json={"restaurant_slug": "mr-biriyaniwala", "session_id": sid, "message": "Actually, make it below ₹250."},
        )
        assert r_voice.status_code == 200
        d_voice = r_voice.json()
        assert d_voice["session_id"] == sid
        assert d_voice["channel"] == "voice"
        assert d_voice["preferences"]["budget_max"] == 250
        v_dishes = d_voice["structured"]["dishes"]
        assert len(v_dishes) >= 1
        assert all(float(d["price_text"].replace("₹", "").strip()) <= 250.0 for d in v_dishes)

        # 5. Persisted session retrieval & restaurant isolation
        r_get = client.get(f"/api/smart-dining/session/{sid}?restaurant_slug=mr-biriyaniwala")
        assert r_get.status_code == 200
        assert r_get.json()["preferences"]["is_veg"] is True
        assert r_get.json()["preferences"]["budget_max"] == 250

        r_iso_sess = client.get(f"/api/smart-dining/session/{sid}?restaurant_slug=other-restaurant")
        assert r_iso_sess.status_code == 403


def test_smart_dining_multi_pref_skip_reset_and_guardrails():
    with TestClient(app) as client:
        # 1. All preferences in one message -> immediate filtered recommendations
        r_all = client.post(
            "/api/smart-dining/message",
            json={
                "restaurant_slug": "mr-biriyaniwala",
                "message": "I'm vegetarian, want something mildly spicy below ₹300, and prefer a filling meal.",
            },
        )
        assert r_all.status_code == 200
        d_all = r_all.json()
        sid = d_all["session_id"]
        assert d_all["preferences"]["is_veg"] is True
        assert d_all["preferences"]["spice_max"] == "mild"
        assert d_all["preferences"]["budget_max"] == 300
        assert d_all["preferences"]["meal_type"] == "filling"
        assert len(d_all["structured"]["dishes"]) >= 1
        for dish in d_all["structured"]["dishes"]:
            assert dish["diet_label"] == "Vegetarian"
            assert dish["available"] is True
            assert float(dish["price_text"].replace("₹", "").strip()) <= 300.0

        # 2. Conservative allergen question
        r_alg = client.post(
            "/api/smart-dining/message",
            json={
                "restaurant_slug": "mr-biriyaniwala",
                "session_id": sid,
                "message": "Does Paneer Butter Masala contain peanuts?",
            },
        )
        assert r_alg.status_code == 200
        assert "check with the restaurant" in r_alg.json()["answer"].lower()

        # 3. Missing review honesty
        r_rev = client.post(
            "/api/smart-dining/message",
            json={
                "restaurant_slug": "mr-biriyaniwala",
                "session_id": sid,
                "message": "Is Flaky Laccha Paratha good?",
            },
        )
        assert r_rev.status_code == 200
        assert "don't have enough customer feedback" in r_rev.json()["answer"].lower()

        # 4. Nutrition/health insufficient info
        r_nut = client.post(
            "/api/smart-dining/message",
            json={"restaurant_slug": "mr-biriyaniwala", "session_id": sid, "message": "Is this dish healthy?"},
        )
        assert r_nut.status_code == 200
        assert "nutritional information" in r_nut.json()["answer"].lower()

        # 5. Off-topic redirect
        r_off = client.post(
            "/api/smart-dining/message",
            json={
                "restaurant_slug": "mr-biriyaniwala",
                "session_id": sid,
                "message": "Can you help me with my mathematics homework?",
            },
        )
        assert r_off.status_code == 200
        assert "restaurant's menu" in r_off.json()["answer"].lower()

        # 6. Foreign dish isolation
        r_for = client.post(
            "/api/smart-dining/message",
            json={"restaurant_slug": "mr-biriyaniwala", "session_id": sid, "message": "Tell me about Ghee Khara Pongal"},
        )
        assert r_for.status_code == 200
        assert r_for.json()["structured"]["layout"] == "insufficient"

        # 7. Reset and Skip
        r_rst = client.post("/api/smart-dining/reset", json={"restaurant_slug": "mr-biriyaniwala", "session_id": sid})
        assert r_rst.status_code == 200
        assert r_rst.json()["preferences"] == {}
        assert r_rst.json()["next_question"]["key"] == "is_veg"

        r_skip = client.post("/api/smart-dining/skip", json={"restaurant_slug": "mr-biriyaniwala", "session_id": sid})
        assert r_skip.status_code == 200
        assert "is_veg" in r_skip.json()["skipped_questions"]
        assert r_skip.json()["next_question"]["key"] == "spice_max"


def test_strict_vegetarian_filtering_all_cases():
    non_veg_terms = ("chicken", "mutton", "lamb", "goat", "beef", "pork", "fish", "prawn", "shrimp", "egg")
    veg_queries = [
        "I want veg food.",
        "Show only vegetarian dishes.",
        "I am vegetarian and prefer spicy food.",
        "Suggest veg food below ₹300.",
        "I don't eat eggs or meat.",
        "Show me vegetarian desserts.",
        "I want something vegetarian and filling.",
    ]
    with TestClient(app) as client:
        for q in veg_queries:
            r = client.post(
                "/api/smart-dining/message",
                json={"restaurant_slug": "mr-biriyaniwala", "message": q},
            )
            assert r.status_code == 200, f"Failed for {q}"
            data = r.json()
            assert data["preferences"].get("is_veg") is True, f"is_veg not True for {q}"
            assert data["preferences"].get("strict_dietary_filter") is True, f"strict_dietary_filter not True for {q}"
            assert data["preferences"].get("dietary_preference") == "vegetarian"
            dishes = (data.get("structured") or {}).get("dishes") or []
            for d in dishes:
                assert d["diet_label"] == "Vegetarian", f"Non-veg returned for {q}: {d}"
                assert d.get("dietary_classification") in ("vegetarian", "vegan")
                assert d["id"] not in ("belgian-chocolate-brownie", "sizzling-brownie-sundae")
                assert d["available"] is True
                blob = f"{d['name']} {' '.join(d.get('ingredients') or [])}".lower()
                assert not any(t in blob for t in non_veg_terms), f"Non-veg ingredient in {d['name']}"

        # Explicit switch to non-veg after veg
        r_start = client.post("/api/smart-dining/message", json={"restaurant_slug": "mr-biriyaniwala", "message": "I want veg food."})
        sid = r_start.json()["session_id"]
        r_switch = client.post(
            "/api/smart-dining/message",
            json={"restaurant_slug": "mr-biriyaniwala", "session_id": sid, "message": "Actually, now show me non-veg dishes."},
        )
        assert r_switch.status_code == 200
        d_sw = r_switch.json()
        assert d_sw["preferences"]["is_veg"] is False
        assert d_sw["preferences"]["dietary_preference"] == "non_vegetarian"
        assert len(d_sw["structured"]["dishes"]) >= 1
        assert any(d["diet_label"] == "Non-Vegetarian" for d in d_sw["structured"]["dishes"])

        # No matching vegetarian dishes (budget ₹10) -> exact honest fallback, never fills with non-veg
        r_none = client.post(
            "/api/smart-dining/message",
            json={"restaurant_slug": "mr-biriyaniwala", "message": "Suggest veg food below ₹10."},
        )
        assert r_none.status_code == 200
        assert r_none.json()["structured"]["dishes"] == []
        assert "couldn't find any verified vegetarian dishes" in r_none.json()["answer"].lower()


def test_checklist_gating_top3_view_more_and_followups():
    with TestClient(app) as client:
        # 1. Start session -> pre-checklist gating on generic recommendation request
        r_start = client.post("/api/smart-dining/start", json={"restaurant_slug": "mr-biriyaniwala"})
        assert r_start.status_code == 200
        sid = r_start.json()["session_id"]

        r_gate = client.post(
            "/api/smart-dining/message",
            json={"restaurant_slug": "mr-biriyaniwala", "session_id": sid, "message": "Suggest something good."},
        )
        assert r_gate.status_code == 200
        d_gate = r_gate.json()
        assert d_gate["structured"]["layout"] == "checklist_required"
        assert "complete your dining preferences first" in d_gate["answer"].lower()

        # 2. Submit full interactive checklist (Vegetarian, Mild, ₹150-300, North & South Indian)
        r_pref = client.post(
            "/api/smart-dining/preferences",
            json={
                "restaurant_slug": "mr-biriyaniwala",
                "session_id": sid,
                "food_preference": "vegetarian",
                "spice_preference": "mild",
                "budget_range": "150_300",
                "cuisines": ["North Indian", "South Indian"],
                "meal_preference": "no_preference",
                "taste_preferences": ["Savoury"],
                "allergies": ["No known allergies"],
            },
        )
        assert r_pref.status_code == 200
        d_pref = r_pref.json()
        assert d_pref["checklist_completed"] is True
        dishes = d_pref["structured"]["dishes"]
        assert len(dishes) == 3
        assert d_pref["structured"]["total_matches"] >= 3
        assert "\n\n" in d_pref["answer"] and len(d_pref["answer"].split("\n\n")) >= 3
        for d in dishes:
            assert d["diet_label"] == "Vegetarian"
            assert d["dietary_classification"] in ("vegetarian", "vegan")
            price_num = float(d["price_text"].replace("₹", "").strip())
            assert 150.0 <= price_num <= 300.0

        # 3. View More Dishes returns full PostgreSQL matches without bloating chat
        r_vm = client.post(
            "/api/smart-dining/view-more",
            json={"restaurant_slug": "mr-biriyaniwala", "session_id": sid, "sort_by": "price_asc"},
        )
        assert r_vm.status_code == 200
        d_vm = r_vm.json()
        assert d_vm["total"] >= 3
        vm_prices = [float(x["price_text"].replace("₹", "").strip()) for x in d_vm["dishes"]]
        assert vm_prices == sorted(vm_prices)
        assert all(x["diet_label"] == "Vegetarian" for x in d_vm["dishes"])

        # 4. Follow-up keeps preferences intact
        r_fu = client.post(
            "/api/smart-dining/message",
            json={"restaurant_slug": "mr-biriyaniwala", "session_id": sid, "message": "Which is the cheapest?"},
        )
        assert r_fu.status_code == 200
        d_fu = r_fu.json()
        assert d_fu["preferences"]["is_veg"] is True
        assert d_fu["preferences"]["checklist_completed"] is True
        assert len(d_fu["structured"]["dishes"]) <= 3

        # 5. Zero-match + "yes" relaxation keeps strict vegetarian & allergy safety while relaxing budget/spice/meal
        r_zero = client.post(
            "/api/smart-dining/preferences",
            json={
                "restaurant_slug": "mr-biriyaniwala",
                "session_id": sid,
                "food_preference": "vegetarian",
                "spice_preference": "not_spicy",
                "budget_range": "below_150",
                "cuisines": ["Indo-Chinese"],
                "meal_preference": "desserts",
            },
        )
        assert r_zero.status_code == 200
        assert r_zero.json()["structured"]["dishes"] == []

        r_yes = client.post(
            "/api/smart-dining/message",
            json={"restaurant_slug": "mr-biriyaniwala", "session_id": sid, "message": "yes"},
        )
        assert r_yes.status_code == 200
        d_yes = r_yes.json()
        assert len(d_yes["structured"]["dishes"]) >= 1
        assert all(d["diet_label"] == "Vegetarian" for d in d_yes["structured"]["dishes"])
