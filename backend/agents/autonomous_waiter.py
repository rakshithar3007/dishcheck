from __future__ import annotations

import json
import logging
import os
import re
import uuid
from datetime import datetime
from typing import Any, TypedDict

from langgraph.graph import END, StateGraph
from sqlalchemy.orm import Session

from backend.agents.time_slots import (
    DEFAULT_TIMEZONE,
    default_categories_for_slot,
    is_kitchen_open,
    resolve_meal_time_slot,
    slot_display_label,
)

from backend.agents.agent_tools import (
    add_to_cart_tool,
    calculate_cart_total_tool,
    customer_review_analysis_tool,
    dish_availability_tool,
    dish_details_tool,
    evaluate_dish_allergen_safety,
    filter_by_budget_and_diet_tool,
    get_cart_tool,
    get_order_status_tool,
    rag_evidence_retrieval_tool,
    resolve_snapshot,
    update_cart_tool,
)
from backend.agents.safety_guard import check_query_safety, sanitize_output_text
from backend.models import Dish, DishReview, Restaurant, SmartDiningSession
from backend.services.rag_service import INSUFFICIENT_MSG

logger = logging.getLogger("dishcheck.autonomous_waiter")

_SPICE_ORDER = {"mild": 1, "mild-medium": 2, "medium": 3, "medium-hot": 4, "hot": 5}


class AutonomousWaiterState(TypedDict, total=False):
    restaurant_id: str
    restaurant_name: str
    currency_symbol: str
    session_id: str
    user_message: str
    intent: str
    constraints: dict[str, Any]
    proposed_meal: dict[str, Any] | None
    cart: dict[str, Any] | None
    answer: str
    evidence: list[dict[str, Any]]
    sources: list[str]
    tools_used: list[str]
    actions: list[str]
    requires_confirmation: bool


def _get_groq_client():
    api_key = os.getenv("GROQ_API_KEY", "").strip()
    if not api_key or api_key == "your_groq_api_key_here":
        return None
    try:
        from groq import Groq
        return Groq(api_key=api_key, timeout=10.0)
    except Exception:
        return None


def _slot_matches_category(dish: Dish, cat_name: str, slot: str) -> bool:
    """Map a meal slot (starter, main_course, drinks, dessert, bread) to actual Dish + Category."""
    c_low = (cat_name or "").lower()
    name_low = (dish.name or "").lower()
    desc_low = f"{dish.short_desc or ''} {dish.detailed_desc or ''}".lower()

    if slot == "starter":
        return "starter" in c_low or "indo-chinese" in c_low
    if slot == "main_course":
        return any(k in c_low for k in ("main course", "biryani", "rice & noodles", "south indian", "seafood & egg"))
    if slot == "drinks":
        return (
            "lassi" in name_low
            or "drink" in name_low
            or "beverage" in name_low
            or "juice" in name_low
            or "shake" in name_low
            or "chai" in name_low
            or "beverage" in c_low
            or ("beverage" in desc_low and "dessert" not in name_low)
        )
    if slot == "dessert":
        if "lassi" in name_low:
            return False
        return "dessert" in c_low
    if slot == "bread":
        return "bread" in c_low or "naan" in name_low or "roti" in name_low or "paratha" in name_low or "kulcha" in name_low
    return True


def _dish_serves_people(dish: Dish) -> int:
    """Inspect portion metadata to see how many people one order serves."""
    km = dict(getattr(dish, "knowledge_meta", None) or {})
    portion = str(km.get("portion_size") or "").lower()
    if any(k in portion for k in ("2", "two", "sharing", "share", "family", "large")):
        return 2
    return 1


def extract_meal_constraints(
    message: str,
    existing_constraints: dict[str, Any] | None = None,
    preserve_categories: bool = False,
    current_time: datetime | None = None,
    timezone_name: str = DEFAULT_TIMEZONE,
) -> dict[str, Any]:
    """Extract structured constraints from natural language while preserving prior session constraints."""
    q = (message or "").lower().strip()
    c = dict(existing_constraints or {})
    c.setdefault("currency", "INR")
    c.setdefault("people", 1)
    c.setdefault("allergy_restrictions", [])
    c.setdefault("required_categories", [])

    # Meal type (explicit mention overrides current time)
    explicit_mt: str | None = None
    for pattern, mt_val in (
        (r"\bbreakfast\b", "breakfast"),
        (r"\blunch\b", "lunch"),
        (r"\b(?:afternoon|tea|snacks?)\b", "afternoon"),
        (r"\bdinner\b", "dinner"),
        (r"\b(?:late_night|late night)\b", "late_night"),
    ):
        if re.search(pattern, q):
            explicit_mt = mt_val
            break

    if explicit_mt:
        c["meal_type"] = explicit_mt
        c["meal_type_assumed"] = False
    elif not c.get("meal_type"):
        c["meal_type"] = resolve_meal_time_slot(now=current_time, timezone_name=timezone_name)
        c["meal_type_assumed"] = True

    # Number of people
    word_nums = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "couple": 2}
    m_people = re.search(r"\bfor\s+(\d+|one|two|three|four|five|six|couple)\b", q)
    if m_people:
        raw_p = m_people.group(1)
        c["people"] = word_nums.get(raw_p, int(raw_p) if raw_p.isdigit() else 1)
    elif re.search(r"\b(\d+)\s*(?:people|persons|guests)\b", q):
        m_p2 = re.search(r"\b(\d+)\s*(?:people|persons|guests)\b", q)
        if m_p2:
            c["people"] = max(1, int(m_p2.group(1)))

    # Budget
    m_budget = re.search(r"(?:under|below|within|max|budget|upto|up to|to|around)\s*(?:₹|rs\.?|inr)?\s*(\d{2,5})", q)
    if not m_budget:
        m_budget = re.search(r"(?:₹|rs\.?|inr)\s*(\d{2,5})", q)
    if m_budget:
        c["budget"] = int(m_budget.group(1))

    # Dietary classification (negation-safe)
    veg_cues = (
        "no non-veg", "no non veg", "no non-vegetarian", "don't eat meat", "do not eat meat",
        "pure veg", "only veg", "only vegetarian", "vegetarian", "veggie", "vegan",
    )
    if any(k in q for k in veg_cues) or re.search(r"(?<!non-)(?<!non )\bveg\b", q):
        c["food_preference"] = "vegan" if "vegan" in q else "vegetarian"
    elif any(k in q for k in ("non-veg", "non vegetarian", "non-vegetarian", "chicken", "mutton", "lamb", "prawn", "fish")):
        c["food_preference"] = "non_vegetarian"

    # Spice preference
    if any(k in q for k in ("not spicy", "no spice", "spice-sensitive", "mildest", "less spicy", "mild")):
        c["spice_preference"] = "mild"
    elif "medium" in q:
        c["spice_preference"] = "medium"
    elif any(k in q for k in ("very spicy", "extra spicy", "hot")):
        c["spice_preference"] = "spicy"

    # Allergies
    allergies = list(c.get("allergy_restrictions") or [])
    allergen_map = {
        "nuts": ("nut-free", "nut free", "no nuts", "no tree nuts", "nuts", "nut", "cashew", "almond", "pistachio"),
        "peanuts": ("peanut-free", "no peanuts", "peanut", "peanuts"),
        "dairy": ("dairy-free", "no dairy", "lactose", "dairy", "milk"),
        "gluten": ("gluten-free", "no gluten", "gluten", "wheat"),
        "soy": ("soy-free", "no soy", "soy"),
        "shellfish": ("no shellfish", "shellfish", "prawn"),
    }
    for key, terms in allergen_map.items():
        if any(t in q for t in terms) and key not in allergies:
            allergies.append(key)
    c["allergy_restrictions"] = allergies

    # Required categories (only overwrite if user explicitly names categories in a planning request)
    cats: list[str] = []
    if any(k in q for k in ("starter", "starters", "appetizer")):
        cats.append("starter")
    if any(k in q for k in ("main course", "main_course", "mains", "main dish", "biryani", "curry")):
        cats.append("main_course")
    if any(k in q for k in ("drink", "drinks", "beverage", "beverages", "lassi")):
        cats.append("drinks")
    if any(k in q for k in ("dessert", "desserts", "sweet", "sweets")):
        cats.append("dessert")
    if any(k in q for k in ("bread", "breads", "naan", "roti", "paratha")):
        cats.append("bread")
    if cats and not preserve_categories:
        c["required_categories"] = cats
        c["explicit_categories"] = True
    elif explicit_mt and not preserve_categories:
        c["required_categories"] = default_categories_for_slot(explicit_mt)
        c["explicit_categories"] = False
    elif not c.get("required_categories") and (
        any(k in q for k in ("meal", "dinner", "lunch", "breakfast", "afternoon", "snacks", "build", "plan", "suggest"))
        or c.get("meal_type")
    ):
        c["required_categories"] = default_categories_for_slot(c.get("meal_type") or "dinner")
        c["explicit_categories"] = False

    return c


def _detect_waiter_intent(message: str, session: SmartDiningSession) -> str:
    """Classify customer message into autonomous waiter intent."""
    q = (message or "").lower().strip()
    has_proposal = bool(session.proposed_meal and (session.proposed_meal or {}).get("items"))

    if any(k in q for k in ("order status", "where is my order", "track order", "my order status")) or re.search(r"\bdc-\d{6}-[a-z0-9]{6}\b", q):
        return "order_status"

    if any(k in q for k in ("show my cart", "view cart", "what is in my cart", "what's in my cart", "my cart", "check cart")):
        return "get_cart"

    if has_proposal and any(k in q for k in ("confirm", "add to cart", "add it to my cart", "add them", "yes add", "looks good", "go ahead")):
        if not any(k in q for k in ("build ", "plan ", "replace", "remove", "cheaper", "less spicy")):
            return "confirm_meal"

    if has_proposal and any(k in q for k in ("cancel", "never mind", "nevermind", "discard")):
        return "cancel_meal"

    if has_proposal and any(k in q for k in ("replace", "swap", "change", "remove", "cheaper", "reduce", "add one", "add a ", "less spicy", "alternative", "another ")):
        return "modify_meal"

    if any(k in q for k in ("build ", "plan ", "create a meal", "combo", "full meal", "dinner for", "lunch for", "breakfast for", "suggest something", "suggest a meal", "suggest me")) or (
        any(k in q for k in ("under ₹", "under rs", "under ", "budget")) and any(k in q for k in ("starter", "main", "drink", "dessert"))
    ):
        return "plan_meal"

    return "rag_or_chat"


def _build_meal_combination(
    db: Session,
    snap: dict[str, Any],
    constraints: dict[str, Any],
    exclude_dish_ids: set[str] | None = None,
    prefer_cheaper_slot: str | None = None,
) -> dict[str, Any]:
    """Select an available, diet-safe, allergen-checked, budget-compliant meal combination."""
    rest: Restaurant = snap["rest"]
    cat_map: dict[str, str] = snap["cat_map"]
    dish_map: dict[str, Dish] = snap["dish_map"]
    reviews_by_dish: dict[str, list[DishReview]] = snap["reviews_by_dish"]

    people = max(1, int(constraints.get("people") or 1))
    budget = constraints.get("budget")
    slots = list(constraints.get("required_categories") or ["starter", "main_course"])
    allergies = list(constraints.get("allergy_restrictions") or [])
    excluded_ids = set(exclude_dish_ids or set())

    filtered = filter_by_budget_and_diet_tool(
        db=db,
        snap=snap,
        food_preference=constraints.get("food_preference"),
        allergy_restrictions=allergies,
        spice_preference=constraints.get("spice_preference"),
        cuisine=constraints.get("cuisine"),
        available_only=True,
    )

    candidates_by_slot: dict[str, list[Dish]] = {s: [] for s in slots}
    for card in filtered["dishes"]:
        d = dish_map.get(card["id"])
        if not d or d.id in excluded_ids:
            continue
        cat_name = cat_map.get(d.category_id, "")
        for s in slots:
            if _slot_matches_category(d, cat_name, s):
                candidates_by_slot[s].append(d)

    missing_slots = [s for s in slots if not candidates_by_slot[s]]
    if missing_slots and not constraints.get("explicit_categories"):
        available_slots = [s for s in slots if candidates_by_slot[s]]
        if available_slots:
            slots = available_slots
            missing_slots = []
    if missing_slots:
        return {
            "success": False,
            "reason": (
                f"I couldn't find available dishes for: {', '.join(missing_slots)} matching your "
                f"diet/spice/allergen filters."
            ),
            "missing_slots": missing_slots,
            "excluded_for_allergens": filtered.get("excluded_for_allergens", []),
        }

    # Determine per-slot quantity based on people & portion info
    is_light_slot = (constraints.get("meal_type") or "").lower() in ("afternoon", "snacks", "late_night")

    def _slot_qty(d: Dish, slot: str) -> tuple[int, str]:
        if slot == "drinks":
            if is_light_slot and people == 1:
                return 1, "1 light serving"
            return people, f"{people} serving(s) (1 per guest)"
        serves = _dish_serves_people(d)
        if people > 1 and serves == 1 and slot == "main_course" and not is_light_slot:
            # Only double main course if budget permits; otherwise 1 sharable main + note
            return 1, "1 standard portion (assumed shared; ask if you'd like 2 portions)"
        return 1, f"1 portion (serves ~{serves})"

    # Score candidates (slot suitability + reviews + featured + price fit)
    mt_key = (constraints.get("meal_type") or "").lower()
    slot_keywords: dict[str, tuple[str, ...]] = {
        "breakfast": ("dosa", "idli", "vada", "croissant", "lassi"),
        "lunch": ("biryani", "pulao", "butter", "kadai", "paratha", "chana", "gulab"),
        "afternoon": ("corn", "hara bhara", "mushroom", "vada", "idli", "chilli paneer", "brownie", "croissant", "tiramisu", "gulab"),
        "snacks": ("corn", "hara bhara", "mushroom", "vada", "chilli paneer", "brownie", "croissant"),
        "dinner": ("tandoori", "seekh", "paneer tikka", "dal makhani", "naan", "phirni", "rogan josh"),
        "late_night": ("corn", "crispy", "brownie", "ice cream", "tiramisu", "lassi"),
    }
    kw_list = slot_keywords.get(mt_key, ())

    for s in slots:
        if prefer_cheaper_slot == s:
            candidates_by_slot[s].sort(key=lambda d: (float(d.price), d.sort_order))
        else:
            def _rank_key(d: Dish):
                revs = reviews_by_dish.get(d.id, [])
                avg = sum(r.overall_rating for r in revs if r.overall_rating) / max(1, len([r for r in revs if r.overall_rating])) if revs else 4.0
                name_low = (d.name or "").lower()
                slot_fit = 0 if any(kw in name_low for kw in kw_list) else 1
                return (slot_fit, 0 if d.is_featured else 1, -avg, float(d.price))
            candidates_by_slot[s].sort(key=_rank_key)

    # Pick initial best combo, then optimize down if over budget
    chosen: dict[str, Dish] = {s: candidates_by_slot[s][0] for s in slots}

    def _compute_combo(sel: dict[str, Dish]) -> dict[str, Any]:
        req_items = []
        portion_notes = {}
        for s in slots:
            d = sel[s]
            q, pnote = _slot_qty(d, s)
            req_items.append({"dish_id": d.id, "quantity": q})
            portion_notes[d.id] = pnote
        totals = calculate_cart_total_tool(db, snap, req_items, people=people)
        return {"totals": totals, "portion_notes": portion_notes}

    combo = _compute_combo(chosen)

    # If over budget, iteratively swap the most expensive slot to cheaper candidates
    if budget is not None:
        limit = float(budget)
        cheapest_only = {s: min(candidates_by_slot[s], key=lambda d: float(d.price)) for s in slots}
        # First try greedy downgrade from highest price slot
        for _ in range(len(slots) * 6):
            if combo["totals"]["total_amount"] <= limit:
                break
            improved = False
            for s in sorted(slots, key=lambda sl: float(chosen[sl].price), reverse=True):
                cheaper = [d for d in candidates_by_slot[s] if float(d.price) < float(chosen[s].price)]
                if cheaper:
                    cheaper.sort(key=lambda d: float(d.price), reverse=True)
                    chosen[s] = cheaper[0]
                    combo = _compute_combo(chosen)
                    improved = True
                    break
            if not improved:
                break

        if combo["totals"]["total_amount"] > limit:
            combo_min = _compute_combo(cheapest_only)
            if combo_min["totals"]["total_amount"] <= limit:
                chosen = cheapest_only
                combo = combo_min
            else:
                return {
                    "success": False,
                    "reason": (
                        f"Even the most affordable matching combination ({rest.currency_symbol}{combo_min['totals']['total_amount']:.2f} "
                        f"including taxes & charges) exceeds your {rest.currency_symbol}{limit:.2f} budget. "
                        "Would you like to raise the budget slightly or remove one course (for example, drinks or starter)?"
                    ),
                    "minimum_possible_total": combo_min["totals"]["total_amount"],
                }

    # Build enriched meal items with reviews, allergen safety, and portion notes
    review_data = customer_review_analysis_tool(db, snap, [d.id for d in chosen.values()])["dish_feedback"]
    items_out: list[dict[str, Any]] = []
    disclosures: list[str] = []

    for s in slots:
        d = chosen[s]
        qty, pnote = _slot_qty(d, s)
        rev = review_data.get(d.id, {})
        safety = evaluate_dish_allergen_safety(d, allergies)
        if allergies:
            if safety["unknown_allergen_info"]:
                disclosures.append(
                    f"{d.name}: no {', '.join(safety['unknown_allergen_info'])} listed in ingredients, but not formally certified allergen-free."
                )
            if safety["unknown_cross_contamination"]:
                disclosures.append(
                    f"{d.name}: cross-contamination info is unknown—please confirm severe allergies with our kitchen staff."
                )
        items_out.append(
            {
                "slot": s,
                "slot_label": s.replace("_", " ").title(),
                "dish_id": d.id,
                "dish_name": d.name,
                "category": cat_map.get(d.category_id, "Menu"),
                "short_desc": d.short_desc,
                "image_url": d.image_url,
                "unit_price": float(d.price),
                "quantity": qty,
                "line_total": round(float(d.price) * qty, 2),
                "is_veg": bool(d.is_veg),
                "dietary_classification": getattr(d, "dietary_classification", "unknown"),
                "spice_level": d.spice_level,
                "portion_note": pnote,
                "rating": rev.get("average_rating"),
                "review_count": rev.get("review_count", 0),
                "review_summary": rev.get("summary_text") or "No verified customer reviews yet.",
                "allergen_safety": safety,
            }
        )

    totals = combo["totals"]
    budget_remaining = round(float(budget) - totals["total_amount"], 2) if budget is not None else None

    return {
        "success": True,
        "restaurant_id": rest.id,
        "restaurant_name": rest.name,
        "currency_symbol": rest.currency_symbol or "₹",
        "people": people,
        "budget": budget,
        "constraints": constraints,
        "items": items_out,
        "subtotal": totals["subtotal"],
        "tax_amount": totals["tax_amount"],
        "packaging_fee": totals["packaging_fee"],
        "total_amount": totals["total_amount"],
        "budget_remaining": budget_remaining,
        "safety_disclosures": list(dict.fromkeys(disclosures))[:6],
    }


def _format_meal_proposal_text(plan: dict[str, Any], rag_notes: list[str]) -> str:
    cur = plan.get("currency_symbol", "₹")
    constraints = plan.get("constraints", {})
    meal_type = constraints.get("meal_type") or "meal"
    meal_label = slot_display_label(meal_type)
    if constraints.get("meal_type_assumed"):
        lines = [
            f"Based on the current time, I've put together a {meal_label} plan for you (let me know if you'd prefer a different meal like lunch or dinner):"
        ]
    else:
        lines = [f"Your {meal_label} plan is ready!"]
    for it in plan["items"]:
        qty_str = f" x{it['quantity']}" if it["quantity"] > 1 else ""
        lines.append(
            f"- {it['slot_label']}: {it['dish_name']}{qty_str} ({it['spice_level']}, {'Veg' if it['is_veg'] else 'Non-Veg'}) — {cur}{it['line_total']:.2f}"
        )
    lines.append(
        f"Subtotal: {cur}{plan['subtotal']:.2f} | Taxes & charges: {cur}{plan['tax_amount'] + plan['packaging_fee']:.2f} | Total: {cur}{plan['total_amount']:.2f}"
    )
    if plan.get("budget_remaining") is not None:
        lines.append(f"Budget remaining: {cur}{plan['budget_remaining']:.2f}")

    # 2–3+ meaningful explanation sentences grounded in retrieved evidence & reviews
    reasons = [
        f"I selected these {len(plan['items'])} courses to match your {plan.get('constraints', {}).get('spice_preference') or 'preferred'} spice preference and keep your {plan['people']}-guest order comfortably within budget.",
        "Each dish was verified as currently available in our kitchen with authoritative menu pricing and portion sizing.",
    ]
    if rag_notes:
        reasons.append(rag_notes[0])
    else:
        top_rated = [it for it in plan["items"] if it.get("review_count", 0) > 0]
        if top_rated:
            reasons.append(f"{top_rated[0]['dish_name']} has positive guest feedback ({top_rated[0]['rating']}★ from {top_rated[0]['review_count']} reviews).")
        else:
            reasons.append("You can confirm below to add this plan to your cart, or ask me to swap, remove, or adjust any dish.")
    lines.append(" ".join(reasons))

    if plan.get("safety_disclosures"):
        lines.append("Allergen & cross-contamination note: " + " ".join(plan["safety_disclosures"][:2]))

    lines.append("Would you like me to confirm and add these items to your cart?")
    return "\n".join(lines)


def _node_understand_and_extract(state: AutonomousWaiterState) -> AutonomousWaiterState:
    return state


def _run_waiter_turn_core(
    db: Session,
    snap: dict[str, Any],
    session: SmartDiningSession,
    message: str,
    current_time: datetime | None = None,
) -> dict[str, Any]:
    rest: Restaurant = snap["rest"]
    tools_used: list[str] = []
    evidence: list[dict[str, Any]] = []
    sources: list[str] = []

    safety_block = check_query_safety(message)
    if safety_block:
        return {
            "session_id": session.id,
            "restaurant_id": rest.id,
            "restaurant_name": rest.name,
            "intent": "safety_blocked",
            "answer": safety_block,
            "proposed_meal": session.proposed_meal,
            "cart": get_cart_tool(db, snap, session),
            "requires_confirmation": bool(session.pending_confirmation),
            "tools_used": [],
            "evidence": [],
            "sources": [],
            "actions": [],
        }

    intent = _detect_waiter_intent(message, session)
    prefs = dict(session.preferences or {})
    tz_name = (rest.schedule or {}).get("timezone") if isinstance(rest.schedule, dict) else None
    constraints = extract_meal_constraints(
        message,
        prefs.get("meal_constraints"),
        current_time=current_time,
        timezone_name=tz_name or DEFAULT_TIMEZONE,
    )

    # 1. Order status
    if intent == "order_status":
        m_id = re.search(r"\b(DC-\d{6}-[A-Z0-9]{6})\b", message.upper())
        res = get_order_status_tool(db, snap, session, order_id=m_id.group(1) if m_id else None)
        tools_used.append("get_order_status")
        if res["found"]:
            o = res["orders"][0]
            ans = (
                f"Order {o['order_id']} is currently '{o['order_status']}' "
                f"(payment: {o['payment_status']}, total: {rest.currency_symbol}{o['total_amount']:.2f})."
            )
        else:
            ans = res.get("message") or "I couldn't find an active order linked to this dining session yet."
        return {
            "session_id": session.id,
            "restaurant_id": rest.id,
            "restaurant_name": rest.name,
            "intent": intent,
            "answer": sanitize_output_text(ans),
            "proposed_meal": session.proposed_meal,
            "cart": get_cart_tool(db, snap, session),
            "requires_confirmation": bool(session.pending_confirmation),
            "tools_used": tools_used,
            "evidence": [],
            "sources": [],
            "actions": [],
        }

    # 2. Get cart
    if intent == "get_cart":
        cart_res = get_cart_tool(db, snap, session)
        tools_used.append("get_cart")
        if not cart_res["items"]:
            ans = "Your cart is currently empty. Tell me what you're in the mood for, or ask me to build a meal!"
        else:
            summary = ", ".join(f"{it['dish_name']} x{it['quantity']}" for it in cart_res["items"])
            ans = f"Your cart has {summary}. Total (including taxes & charges): {cart_res['currency_symbol']}{cart_res['total_amount']:.2f}."
        return {
            "session_id": session.id,
            "restaurant_id": rest.id,
            "restaurant_name": rest.name,
            "intent": intent,
            "answer": ans,
            "proposed_meal": session.proposed_meal,
            "cart": cart_res,
            "requires_confirmation": bool(session.pending_confirmation),
            "tools_used": tools_used,
            "evidence": [],
            "sources": [],
            "actions": [],
        }

    # 3. Confirm proposed meal -> add to cart
    if intent == "confirm_meal":
        plan = session.proposed_meal or {}
        items_to_add = [{"dish_id": it["dish_id"], "quantity": it["quantity"]} for it in plan.get("items", [])]
        if not items_to_add:
            ans = "There is no pending meal plan to confirm right now. Ask me to build a meal first!"
            return {
                "session_id": session.id,
                "restaurant_id": rest.id,
                "restaurant_name": rest.name,
                "intent": intent,
                "answer": ans,
                "proposed_meal": None,
                "cart": get_cart_tool(db, snap, session),
                "requires_confirmation": False,
                "tools_used": ["get_cart"],
                "evidence": [],
                "sources": [],
                "actions": [],
            }
        idem_key = f"meal-{session.id}-{hash(json.dumps(items_to_add, sort_keys=True))}"
        add_res = add_to_cart_tool(db, snap, session, items_to_add, confirmed=True, idempotency_key=idem_key)
        tools_used.extend(["dish_availability", "add_to_cart", "calculate_cart_total"])
        if add_res.get("added"):
            ans = (
                f"Done! I've added your confirmed meal to the cart. "
                f"Updated cart total: {add_res['currency_symbol']}{add_res['total_amount']:.2f}."
            )
            session.proposed_meal = None
            session.pending_confirmation = False
            db.commit()
        else:
            ans = add_res.get("error") or "Unable to add the meal to your cart right now."
        return {
            "session_id": session.id,
            "restaurant_id": rest.id,
            "restaurant_name": rest.name,
            "intent": intent,
            "answer": ans,
            "proposed_meal": session.proposed_meal,
            "cart": add_res,
            "requires_confirmation": False,
            "tools_used": tools_used,
            "evidence": [],
            "sources": [],
            "actions": ["cart_updated"] if add_res.get("added") else [],
        }

    # 4. Cancel proposed meal
    if intent == "cancel_meal":
        session.proposed_meal = None
        session.pending_confirmation = False
        db.commit()
        return {
            "session_id": session.id,
            "restaurant_id": rest.id,
            "restaurant_name": rest.name,
            "intent": intent,
            "answer": "No problem—I've cleared that meal proposal without changing your cart. Let me know what you'd like instead!",
            "proposed_meal": None,
            "cart": get_cart_tool(db, snap, session),
            "requires_confirmation": False,
            "tools_used": [],
            "evidence": [],
            "sources": [],
            "actions": [],
        }

    # 5. Plan or Modify meal
    if intent in ("plan_meal", "modify_meal"):
        kitchen_open, closed_msg = is_kitchen_open(
            rest.schedule,
            now=current_time,
            timezone_name=tz_name or DEFAULT_TIMEZONE,
        )
        if not kitchen_open:
            return {
                "session_id": session.id,
                "restaurant_id": rest.id,
                "restaurant_name": rest.name,
                "intent": intent,
                "answer": closed_msg or "Sorry, the kitchen is currently closed.",
                "proposed_meal": None,
                "cart": get_cart_tool(db, snap, session),
                "requires_confirmation": False,
                "tools_used": tools_used,
                "evidence": [],
                "sources": [],
                "actions": [],
            }
        q_low = message.lower()
        exclude_ids: set[str] = set()
        cheaper_slot: str | None = None
        prev_plan = dict(session.proposed_meal or {})

        if intent == "modify_meal" and prev_plan:
            # Preserve prior constraints and apply targeted deltas without wiping other courses
            constraints = extract_meal_constraints(
                message,
                prev_plan.get("constraints") or constraints,
                preserve_categories=True,
            )
            slots = list(constraints.get("required_categories") or [it["slot"] for it in prev_plan.get("items", [])])
            if "remove" in q_low:
                for sl, terms in (("drinks", ("drink", "drinks", "lassi")), ("starter", ("starter", "starters")), ("dessert", ("dessert", "desserts")), ("bread", ("bread", "naan"))):
                    if any(t in q_low for t in terms) and sl in slots:
                        slots = [s for s in slots if s != sl]
            if "add" in q_low and "dessert" in q_low and "dessert" not in slots:
                slots.append("dessert")
            if "add" in q_low and "drink" in q_low and "drinks" not in slots:
                slots.append("drinks")
            if any(k in q_low for k in ("replace", "swap", "another", "alternative", "cheaper")):
                for it in prev_plan.get("items", []):
                    if it["slot"] in q_low or it["slot_label"].lower() in q_low or "another" in q_low or "alternative" in q_low:
                        exclude_ids.add(it["dish_id"])
                        if "cheaper" in q_low:
                            cheaper_slot = it["slot"]
            constraints["required_categories"] = slots

        plan = _build_meal_combination(
            db=db,
            snap=snap,
            constraints=constraints,
            exclude_dish_ids=exclude_ids,
            prefer_cheaper_slot=cheaper_slot,
        )
        tools_used.extend(["filter_by_budget_and_diet", "calculate_cart_total", "review_analysis", "dietary_allergen"])

        if not plan.get("success"):
            return {
                "session_id": session.id,
                "restaurant_id": rest.id,
                "restaurant_name": rest.name,
                "intent": intent,
                "answer": plan.get("reason") or "I couldn't build a meal matching all of those constraints.",
                "proposed_meal": session.proposed_meal,
                "cart": get_cart_tool(db, snap, session),
                "requires_confirmation": bool(session.pending_confirmation),
                "tools_used": tools_used,
                "evidence": [],
                "sources": [],
                "actions": [],
            }

        # Fetch RAG evidence for the chosen dishes
        rag_res = rag_evidence_retrieval_tool(
            db=db,
            snap=snap,
            question=message,
            eligible_dish_ids=[it["dish_id"] for it in plan["items"]],
            strict_vegetarian=(constraints.get("food_preference") in ("vegetarian", "vegan")),
            top_k=4,
        )
        tools_used.append("rag_evidence")
        evidence = rag_res.get("matches", [])
        rag_notes = [m.get("document", "")[:180] for m in evidence if m.get("document")]
        sources = list(dict.fromkeys((m.get("metadata") or {}).get("dish_name", "") for m in evidence if (m.get("metadata") or {}).get("dish_name")))

        prefs["meal_constraints"] = constraints
        session.preferences = prefs
        session.proposed_meal = plan
        session.pending_confirmation = True
        db.commit()

        ans = _format_meal_proposal_text(plan, rag_notes)
        return {
            "session_id": session.id,
            "restaurant_id": rest.id,
            "restaurant_name": rest.name,
            "intent": intent,
            "answer": sanitize_output_text(ans),
            "proposed_meal": plan,
            "cart": get_cart_tool(db, snap, session),
            "requires_confirmation": True,
            "tools_used": tools_used,
            "evidence": evidence,
            "sources": sources,
            "actions": ["confirm_meal", "modify_meal", "find_alternatives", "cancel"],
        }

    # 5b. Nutrition / calorie / macro / what-if / cart nutrition queries from PostgreSQL
    from backend.services.rag_service import _detect_intent
    if _detect_intent(message) == "nutrition" or any(k in (message or "").lower() for k in ("without ", "remove ", "reduce oil", "calorie", "calories", "kcal", "protein", "sodium", "sugar")):
        from backend.services.nutrition_service import answer_nutrition_question
        msg_low = (message or "").lower()
        matched_d = next((d for d in snap["dishes"] if d.name.lower() in msg_low), None)
        nut_out = answer_nutrition_question(
            db,
            rest.id,
            message,
            explicit_dish=matched_d,
            cart_items=list(session.cart_items or []),
        )
        return {
            "session_id": session.id,
            "restaurant_id": rest.id,
            "restaurant_name": rest.name,
            "intent": "nutrition",
            "answer": nut_out["answer"],
            "structured": nut_out["structured"],
            "proposed_meal": session.proposed_meal,
            "cart": get_cart_tool(db, snap, session),
            "requires_confirmation": bool(session.pending_confirmation),
            "tools_used": ["dish_nutrition"],
            "evidence": [],
            "sources": nut_out.get("sources") or ["postgresql:dish_nutrition"],
            "actions": [],
        }

    # 6. Fallback to existing Smart Dining / RAG pipeline
    from backend.agents.smart_dining_orchestrator import process_smart_dining_turn
    sd_res = process_smart_dining_turn(
        db=db,
        restaurant_id_or_slug=rest.id,
        message=message,
        session_id=session.id,
    )
    sd_res["proposed_meal"] = session.proposed_meal
    sd_res["cart"] = get_cart_tool(db, snap, session)
    sd_res["requires_confirmation"] = bool(session.pending_confirmation)
    sd_res.setdefault("intent", "rag_or_chat")
    return sd_res


def run_autonomous_waiter(
    db: Session,
    restaurant_id_or_slug: str,
    message: str,
    session_id: str | None = None,
    language: str | None = None,
    current_time: datetime | None = None,
) -> dict[str, Any]:
    """Run the LangGraph-orchestrated Autonomous Dining & Cart-Building Waiter with multilingual support."""
    from backend.agents.smart_dining_orchestrator import get_or_create_session
    from backend.services.i18n_service import detect_language, localize_response, translate_query_to_english

    session, snap = get_or_create_session(db, session_id, restaurant_id_or_slug)
    rest: Restaurant = snap["rest"]

    target_lang = detect_language(message, preferred_language=language or getattr(session, "language_code", "en"))
    session.language_code = target_lang
    en_message = translate_query_to_english(message, target_lang) if target_lang != "en" else message

    def _exec_node(state: AutonomousWaiterState) -> AutonomousWaiterState:
        out = _run_waiter_turn_core(db, snap, session, state["user_message"], current_time=current_time)
        return {**state, **out}

    graph = StateGraph(AutonomousWaiterState)
    graph.add_node("understand", _node_understand_and_extract)
    graph.add_node("execute", _exec_node)
    graph.set_entry_point("understand")
    graph.add_edge("understand", "execute")
    graph.add_edge("execute", END)
    compiled = graph.compile()

    result = compiled.invoke(
        {
            "restaurant_id": rest.id,
            "restaurant_name": rest.name,
            "currency_symbol": rest.currency_symbol or "₹",
            "session_id": session.id,
            "user_message": en_message or message,
        }
    )

    final_answer = result.get("answer", "")
    if target_lang != "en" and final_answer:
        final_answer = localize_response(final_answer, target_lang)

    hist = list(session.conversation_history or [])
    hist.append({"role": "user", "content": message})
    hist.append({"role": "assistant", "content": final_answer})
    session.conversation_history = hist[-30:]
    db.commit()

    return {
        "session_id": session.id,
        "restaurant_id": rest.id,
        "restaurant_name": rest.name,
        "language": target_lang,
        "intent": result.get("intent", "rag_or_chat"),
        "answer": final_answer,
        "proposed_meal": result.get("proposed_meal"),
        "cart": result.get("cart"),
        "requires_confirmation": bool(result.get("requires_confirmation", False)),
        "tools_used": result.get("tools_used", []),
        "evidence": result.get("evidence", []),
        "sources": result.get("sources", []),
        "actions": result.get("actions", []),
    }


def confirm_meal_action(
    db: Session,
    restaurant_id_or_slug: str,
    session_id: str,
    idempotency_key: str | None = None,
) -> dict[str, Any]:
    """Explicitly confirm and add the session's proposed meal to the cart."""
    snap = resolve_snapshot(db, restaurant_id_or_slug)
    if not snap:
        raise ValueError(f"Restaurant '{restaurant_id_or_slug}' not found.")
    rest: Restaurant = snap["rest"]
    session = db.query(SmartDiningSession).filter(SmartDiningSession.id == session_id).first()
    if not session or session.restaurant_id != rest.id:
        raise ValueError("Dining session not found for this restaurant.")

    plan = session.proposed_meal or {}
    items = [{"dish_id": it["dish_id"], "quantity": it["quantity"]} for it in plan.get("items", [])]
    if not items:
        return {
            "added": False,
            "message": "No pending meal proposal to confirm.",
            "cart": get_cart_tool(db, snap, session),
        }

    key = idempotency_key or f"confirm-{session.id}-{hash(json.dumps(items, sort_keys=True))}"
    res = add_to_cart_tool(db, snap, session, items, confirmed=True, idempotency_key=key)
    if res.get("added"):
        session.proposed_meal = None
        session.pending_confirmation = False
        db.commit()
    return {
        "added": bool(res.get("added")),
        "idempotent_replay": bool(res.get("idempotent_replay")),
        "message": res.get("message") or res.get("error", ""),
        "cart": res,
    }
