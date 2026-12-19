from __future__ import annotations

import logging
import re
import uuid
from typing import Any, TypedDict

from langgraph.graph import END, StateGraph
from sqlalchemy.orm import Session

from backend.agents.agent_tools import (
    customer_review_analysis_tool,
    dietary_allergen_verification_tool,
    dish_availability_tool,
    dish_details_tool,
    menu_search_tool,
    rag_evidence_retrieval_tool,
    resolve_snapshot,
)
from backend.agents.safety_guard import check_query_safety, sanitize_output_text
from backend.models import Dish, Restaurant, SmartDiningSession
from backend.services.rag_service import (
    INSUFFICIENT_MSG,
    _detect_intent,
    _embed_texts,
    _is_foreign_dish_query,
    _is_off_topic,
    _match_dish_in_question,
    get_collection,
)

logger = logging.getLogger("dishcheck.smart_dining")

GREETING_TEXT = (
    "Hello! Welcome to {restaurant_name}. I'm DishCheck, your AI dining assistant. "
    "I can help you find dishes based on your taste, preferences and budget. "
    "Would you like me to help you choose something?"
)

QUESTION_CATALOG: list[tuple[str, str, list[str]]] = [
    ("is_veg", "Are you looking for vegetarian or non-vegetarian food today?", ["Vegetarian", "Non-Vegetarian", "You decide"]),
    ("spice_max", "Do you prefer something spicy or mildly flavoured?", ["Mildly spiced", "Medium spice", "Spicy"]),
    ("budget_max", "Do you have a budget per dish in mind?", ["Below ₹250", "Below ₹350", "No budget limit"]),
    ("meal_type", "Would you prefer a filling meal, a starter, or a dessert?", ["Something filling", "Light / Starter", "Dessert"]),
]


class SmartDiningState(TypedDict, total=False):
    restaurant_id: str
    restaurant_name: str
    currency_symbol: str
    session_id: str
    channel: str
    user_message: str
    selected_dish_id: str | None
    preferences: dict[str, Any]
    skipped_questions: list[str]
    pending_question_key: str | None
    conversation_history: list[dict[str, str]]
    last_recommendations: list[dict[str, Any]]
    route: str
    next_question: dict[str, Any] | None
    stage: str
    answer: str
    structured: dict[str, Any]
    sources: list[str]
    evidence: list[dict[str, Any]]
    tools_used: list[str]
    actions: list[str]


def _extract_preferences_from_text(text: str, current_prefs: dict[str, Any], pending_key: str | None) -> tuple[dict[str, Any], bool]:
    """Parse natural-language preferences, corrections, and immediate-recommend cues."""
    q = text.lower().strip()
    prefs = dict(current_prefs or {})
    immediate = False

    # Negation-safe dietary parsing: check vegetarian / no-meat / no-egg cues BEFORE non-veg
    veg_cues = (
        "no non-veg", "no non veg", "no non-vegetarian",
        "don't eat meat", "do not eat meat", "don't eat eggs", "do not eat eggs",
        "no meat", "no chicken", "no egg", "no eggs",
        "pure veg", "only veg", "only vegetarian", "vegetarian", "veggie", "vegan",
    )
    if any(k in q for k in veg_cues) or re.search(r"(?<!non-)(?<!non )\bveg\b", q):
        prefs["is_veg"] = True
        prefs["dietary_preference"] = "vegetarian"
        prefs["strict_dietary_filter"] = True
        prefs["excluded_categories"] = ["non_vegetarian", "eggetarian", "unknown"]
    elif any(k in q for k in ("non-veg", "non vegetarian", "non-vegetarian", "chicken", "lamb", "goat", "mutton", "prawn", "fish", "seafood")):
        prefs["is_veg"] = False
        prefs["dietary_preference"] = "non_vegetarian"
        prefs["strict_dietary_filter"] = False
        prefs["excluded_categories"] = []

    # Spice level & corrections ("make it less spicy", "not too spicy")
    if any(k in q for k in ("not spicy", "not too spicy", "less spicy", "mildly", "mildest", "mild", "spice-sensitive", "no spice")):
        prefs["spice_max"] = "mild"
    elif "medium" in q:
        prefs["spice_max"] = "medium"
    elif any(k in q for k in ("very spicy", "hot", "spicy")):
        prefs["spice_max"] = "spicy"

    # Budget extraction
    budget_match = re.search(r"(?:below|under|within|less than|max|budget(?:\s+of)?|around)\s*(?:₹|rs\.?|inr)?\s*(\d{2,4})", q)
    if not budget_match and pending_key == "budget_max":
        budget_match = re.search(r"(?:₹|rs\.?|inr)?\s*(\d{2,4})", q)
    if budget_match:
        prefs["budget_max"] = int(budget_match.group(1))
    elif any(k in q for k in ("no budget", "any budget", "doesn't matter", "no limit")):
        prefs["budget_max"] = None

    # Meal type
    if any(k in q for k in ("filling", "heavy", "full meal", "dinner", "lunch", "main course")):
        prefs["meal_type"] = "filling"
    elif any(k in q for k in ("light", "snack", "starter", "starters", "appetizer")):
        prefs["meal_type"] = "light"
    elif any(k in q for k in ("dessert", "desserts", "sweet", "ice cream", "brownie", "cake")):
        prefs["meal_type"] = "dessert"
    elif "biryani" in q:
        prefs["meal_type"] = "biryani"

    # Allergies / ingredients to avoid
    avoid = list(prefs.get("avoid_ingredients") or [])
    for allergen_kw in ("peanut", "peanuts", "dairy", "milk", "nut", "nuts", "cashew", "almond", "pistachio", "gluten", "shellfish"):
        if any(p in q for p in (f"no {allergen_kw}", f"without {allergen_kw}", f"avoid {allergen_kw}", f"allergic to {allergen_kw}")):
            norm = allergen_kw.rstrip("s")
            if norm not in avoid:
                avoid.append(norm)
    if avoid:
        prefs["avoid_ingredients"] = avoid

    if any(k in q for k in ("you decide", "surprise me", "show me", "recommend", "suggest", "what do you recommend", "show more")):
        immediate = True

    return prefs, immediate


def _pick_next_question(prefs: dict[str, Any], skipped: list[str]) -> dict[str, Any] | None:
    for key, prompt, quick in QUESTION_CATALOG:
        if key in skipped:
            continue
        if key == "budget_max" and "budget_max" in prefs:
            continue
        if key != "budget_max" and prefs.get(key) is not None:
            continue
        return {"key": key, "prompt": prompt, "quick_replies": quick}
    return None


def _build_reason(card: dict[str, Any], prefs: dict[str, Any]) -> str:
    parts: list[str] = [card.get("diet_label", "Menu item"), f"{card.get('spice_level', 'Medium')} spice", card.get("price_text", "")]
    if prefs.get("budget_max") is not None:
        parts.append(f"within ₹{prefs['budget_max']} budget")
    fb = card.get("feedback") or {}
    if fb.get("average_rating"):
        parts.append(f"rated {fb['average_rating']}/5 ({fb.get('review_count', 0)} reviews)")
    return " · ".join(p for p in parts if p)


def _build_explanation(rest_name: str, currency: str, prefs: dict[str, Any], cards: list[dict[str, Any]], total_matches: int) -> str:
    pref_bits: list[str] = []
    dp = prefs.get("dietary_preference")
    if dp == "vegetarian" or prefs.get("is_veg") is True:
        pref_bits.append("vegetarian dishes")
    elif dp == "non_vegetarian" or prefs.get("is_veg") is False:
        pref_bits.append("non-vegetarian dishes")
    if prefs.get("spice_max"):
        pref_bits.append(f"{str(prefs['spice_max']).replace('_', ' ')} spice")
    if prefs.get("budget_min") is not None and prefs.get("budget_max") is not None:
        pref_bits.append(f"a {currency}{prefs['budget_min']}–{currency}{prefs['budget_max']} budget")
    elif prefs.get("budget_max") is not None:
        pref_bits.append(f"a budget below {currency}{prefs['budget_max']}")
    elif prefs.get("budget_min") is not None:
        pref_bits.append(f"a budget above {currency}{prefs['budget_min']}")
    if prefs.get("cuisines"):
        pref_bits.append(", ".join(prefs["cuisines"]))
    if prefs.get("meal_type") and prefs["meal_type"] not in ("no_preference", "no preference"):
        pref_bits.append(f"{str(prefs['meal_type']).replace('_', ' ')} options")

    pref_summary = ", ".join(pref_bits) if pref_bits else "your dining preferences"
    line1 = f"Based on your preference for {pref_summary}, I filtered {rest_name}'s live menu to find verified matching options."

    allergy_note = ""
    if prefs.get("avoid_ingredients"):
        allergy_note = (
            f" I also applied a precautionary filter excluding {', '.join(prefs['avoid_ingredients'])} "
            "(please confirm cross-contact details with staff, as unknown allergen status is never treated as allergen-free)."
        )
    rev_count = sum((c.get("feedback") or {}).get("review_count", 0) for c in cards)
    rev_part = f" and {rev_count} verified guest review(s)" if rev_count > 0 else " and documented ingredient details"
    line2 = f"I checked live dish availability{rev_part} to rank the best matches.{allergy_note}"

    names = ", ".join(c["name"] for c in cards[:3])
    more_txt = f" ({total_matches} total matches available via View More Dishes)" if total_matches > 3 else ""
    line3 = f"Here are the top {len(cards[:3])} dishes that best match your preferences: {names}.{more_txt}"
    return f"{line1}\n\n{line2}\n\n{line3}"


def _run_orchestrator_turn(db: Session, snap: dict[str, Any], state_in: SmartDiningState) -> SmartDiningState:
    rest: Restaurant = snap["rest"]
    dishes: list[Dish] = snap["dishes"]
    dish_map: dict[str, Dish] = snap["dish_map"]
    q = state_in["user_message"].strip()
    turn_q_vec: list[float] | None = None

    def _get_q_vec() -> list[float] | None:
        nonlocal turn_q_vec
        if turn_q_vec is None:
            from backend.services.rag_service import _embed_lock
            if not _embed_lock.acquire(timeout=3.0):
                return None
            try:
                turn_q_vec = _embed_texts([q])[0]
            finally:
                _embed_lock.release()
        return turn_q_vec

    def node_parse(state: SmartDiningState) -> SmartDiningState:
        blocked = check_query_safety(q)
        if blocked:
            return {
                **state,
                "route": "blocked",
                "stage": "follow_up",
                "answer": blocked,
                "structured": {"layout": "insufficient", "heading": "Safety Policy", "summary": blocked, "dishes": []},
                "sources": [],
                "evidence": [],
                "tools_used": [],
                "actions": ["restart"],
            }

        prefs, immediate = _extract_preferences_from_text(
            q, state.get("preferences") or {}, state.get("pending_question_key")
        )
        matched_dish = _match_dish_in_question(q, dishes)
        if not matched_dish and state.get("selected_dish_id") in dish_map:
            matched_dish = dish_map[state["selected_dish_id"]]

        intent = _detect_intent(q)

        # Foreign dish isolation check (reuses single per-turn embedding)
        try:
            col, _, _ = get_collection()
            q_vec = _get_q_vec()
            is_foreign = _is_foreign_dish_query(db, col, q_vec, rest.id, q, dishes)
        except Exception:
            is_foreign = False

        if is_foreign:
            return {
                **state,
                "preferences": prefs,
                "route": "insufficient",
                "stage": "follow_up",
                "answer": INSUFFICIENT_MSG,
                "structured": {"layout": "insufficient", "heading": "Not on this menu", "summary": INSUFFICIENT_MSG, "dishes": []},
                "sources": [],
                "evidence": [],
                "tools_used": ["rag_evidence"],
                "actions": ["show_menu", "restart"],
            }

        if intent == "nutrition" or any(k in q.lower() for k in ("healthy", "health", "nutritious", "low calorie")):
            msg = (
                "I don't have enough verified nutritional information to determine whether this dish is healthy. "
                "I can share its available ingredients and other menu details instead."
            )
            return {
                **state,
                "preferences": prefs,
                "route": "nutrition",
                "stage": "follow_up",
                "answer": msg,
                "structured": {"layout": "insufficient", "heading": "Nutritional Information", "summary": msg, "dishes": []},
                "sources": [],
                "evidence": [],
                "tools_used": [],
                "actions": ["show_menu"],
            }

        # Check off-topic only if not answering a pending waiter question and not a preference answer
        is_pref_answer = bool(
            immediate
            or any(k in prefs for k in ("is_veg", "spice_max", "budget_max", "meal_type", "avoid_ingredients"))
            and len(q.split()) <= 5
        )
        if _is_off_topic(q, dishes) and not is_pref_answer and matched_dish is None and intent == "general":
            msg = "I'm here to help you explore this restaurant's menu and choose dishes. Would you like me to recommend something to eat?"
            return {
                **state,
                "preferences": prefs,
                "route": "off_topic",
                "stage": "greeting",
                "answer": msg,
                "structured": {"layout": "off_topic", "heading": "Smart Dining Assistant", "summary": msg, "dishes": []},
                "sources": [],
                "evidence": [],
                "tools_used": [],
                "actions": ["recommend"],
            }

        # Relax non-safety filters if user confirms after a zero-match prompt ("yes", "sure", "ok", "relax")
        if (
            not (state.get("last_recommendations") or [])
            and q.lower().strip(" .!?") in ("yes", "yeah", "yep", "sure", "ok", "okay", "please", "relax", "yes please", "show other options")
        ):
            prefs = dict(prefs)
            prefs["budget_min"] = None
            prefs["budget_max"] = None
            if prefs.get("spice_max") in ("not_spicy", "mild"):
                prefs["spice_max"] = "medium"
            else:
                prefs["spice_max"] = None
            prefs["cuisines"] = []
            prefs["meal_type"] = "no_preference"
            return {**state, "preferences": prefs, "route": "recommend", "next_question": None}

        # Pre-checklist gating: if user asks for generic recommendation before completing checklist & gave no prefs
        has_inline_pref = any(
            (k == "budget_max" and prefs.get(k) is not None) or (k != "budget_max" and prefs.get(k) is not None)
            for k in ("is_veg", "spice_max", "budget_max", "meal_type")
        )
        if (
            not prefs.get("checklist_completed")
            and not has_inline_pref
            and matched_dish is None
            and intent == "general"
            and any(k in q.lower() for k in ("suggest", "recommend", "what should i eat", "best dish", "something good", "help me choose"))
        ):
            gate_msg = (
                "Absolutely! Before I recommend anything, I'd like to understand your food preferences "
                "so I can suggest dishes that match your taste. Let's complete your dining preferences first."
            )
            return {
                **state,
                "preferences": prefs,
                "route": "checklist_gate",
                "stage": "checklist",
                "answer": gate_msg,
                "structured": {"layout": "checklist_required", "heading": "Let's Find Your Perfect Meal!", "summary": gate_msg, "dishes": []},
                "sources": [],
                "evidence": [],
                "tools_used": [],
                "actions": ["complete_checklist"],
            }

        # Direct dish follow-up (ingredients, allergens, reviews, spice, price)
        followup_dish_id = matched_dish.id if matched_dish is not None else None
        if (
            followup_dish_id is None
            and (state.get("last_recommendations") or [])
            and any(k in q.lower() for k in ("this dish", "that dish", "is it good", "is this good", "worth it"))
        ):
            followup_dish_id = state["last_recommendations"][0]

        if followup_dish_id is not None and (
            intent in ("allergen", "ingredients", "reviews", "spice", "price", "preparation")
            or any(k in q.lower() for k in ("good", "how is", "worth it"))
        ):
            return {
                **state,
                "preferences": prefs,
                "selected_dish_id": followup_dish_id,
                "route": "dish_followup",
            }

        # Direct allergen/review/menu query across the menu
        if intent in ("allergen", "reviews", "top_rated", "mixed_reviews", "desserts", "unavailable", "price_filter"):
            return {**state, "preferences": prefs, "route": "recommend"}

        # Count how many preferences we now know
        known_count = sum(
            1 for k in ("is_veg", "spice_max", "budget_max", "meal_type")
            if (k == "budget_max" and k in prefs) or (k != "budget_max" and prefs.get(k) is not None)
        )
        next_q = _pick_next_question(prefs, state.get("skipped_questions") or [])

        # Stop asking once we have >=2 preferences (or immediate cue, or no more questions)
        if immediate or known_count >= 2 or next_q is None:
            return {**state, "preferences": prefs, "route": "recommend", "next_question": None}

        return {
            **state,
            "preferences": prefs,
            "route": "ask_question",
            "next_question": next_q,
            "pending_question_key": next_q["key"],
            "stage": "gathering_preferences",
        }

    def node_ask_question(state: SmartDiningState) -> SmartDiningState:
        nq = state["next_question"]
        prefs = state.get("preferences") or {}
        ack_parts = []
        if prefs.get("is_veg") is True:
            ack_parts.append("vegetarian")
        elif prefs.get("is_veg") is False:
            ack_parts.append("non-vegetarian")
        if prefs.get("spice_max"):
            ack_parts.append(f"{prefs['spice_max']} spice")
        if prefs.get("budget_max") is not None:
            ack_parts.append(f"under {rest.currency_symbol}{prefs['budget_max']}")
        ack = f"Got it ({', '.join(ack_parts)}). " if ack_parts else ""
        return {
            **state,
            "answer": f"{ack}{nq['prompt']}",
            "structured": {"layout": "question", "heading": "Smart Dining Preferences", "summary": nq["prompt"], "dishes": []},
            "sources": [],
            "evidence": [],
            "tools_used": [],
            "actions": ["skip_question", "recommend_now"],
        }

    def node_dish_followup(state: SmartDiningState) -> SmartDiningState:
        did = state.get("selected_dish_id")
        det = dish_details_tool(db, snap, dish_id=did, question=q)
        rev_res = customer_review_analysis_tool(db, snap, dish_ids=[did] if did else None)
        rev_fb = (rev_res.get("dish_feedback") or {}).get(did, {}) if did else {}
        da = dietary_allergen_verification_tool(db, snap, dish_ids=[did] if did else None, question=q)
        rag = rag_evidence_retrieval_tool(db, snap, question=q, dish_id=did, q_vec=_get_q_vec(), top_k=4)
        avail = dish_availability_tool(db, snap, dish_ids=[did] if did else None)

        dish_card = det.get("dish")
        if not dish_card:
            return {
                **state,
                "stage": "follow_up",
                "answer": INSUFFICIENT_MSG,
                "structured": {"layout": "insufficient", "heading": "Dish Not Found", "summary": INSUFFICIENT_MSG, "dishes": []},
                "sources": [],
                "evidence": [],
                "tools_used": ["dish_details"],
                "actions": ["show_more"],
            }

        dish_card["feedback"] = rev_fb
        intent = _detect_intent(q)
        if intent == "allergen":
            allergen_term = next((t for t in ("peanut", "peanuts", "dairy", "milk", "nut", "nuts", "gluten", "shellfish") if t in q.lower()), None)
            all_blob = " ".join(dish_card.get("allergens") or [] + dish_card.get("ingredients") or []).lower()
            if allergen_term and allergen_term.rstrip("s") in all_blob:
                ans = (
                    f"Yes. The available ingredient information lists {allergen_term} in {dish_card['name']}. "
                    "If you have an allergy, please confirm preparation and cross-contact details directly with the restaurant before ordering."
                )
            else:
                ans = (
                    f"I couldn't verify whether {dish_card['name']} contains {allergen_term or 'that allergen'} from the available information. "
                    "Recorded allergens: "
                    f"{', '.join(dish_card.get('allergens') or ['None listed'])}. Please check with the restaurant before ordering, especially if you have an allergy."
                )
        elif intent == "reviews" or any(k in q.lower() for k in ("good", "how is", "worth it")):
            fb = rev_fb
            if fb.get("review_count", 0) == 0:
                ans = "I don't have enough customer feedback about this dish to give you a reliable review summary."
            else:
                liked = "; ".join(fb.get("liked") or [])
                disliked = "; ".join(fb.get("disliked") or [])
                ans = f"Based on {fb['review_count']} verified review(s) (avg {fb.get('average_rating')}/5): "
                if liked:
                    ans += f"Guests liked: {liked} "
                if disliked:
                    ans += f"Some guests also noted: {disliked} "
                ans += "Taste is subjective, but these reviews may help you decide."
        elif intent == "spice":
            ans = f"The menu classifies {dish_card['name']} as {dish_card['spice_level']} spice."
        elif intent == "price":
            ans = f"{dish_card['name']} is priced at {dish_card['price_text']} ({'Available' if dish_card['available'] else 'Currently unavailable'})."
        else:
            ing = ", ".join(dish_card.get("ingredients") or []) or "Not specified"
            ans = f"{dish_card['name']} ({dish_card['price_text']}, {dish_card['spice_level']} spice) is prepared with: {ing}."

        return {
            **state,
            "stage": "follow_up",
            "answer": sanitize_output_text(ans),
            "structured": {"layout": "single_dish", "heading": dish_card["name"], "summary": ans, "dishes": [dish_card]},
            "sources": [f"{h['chunk_type']}:{h['dish_id']}" for h in rag.get("hits", [])],
            "evidence": rag.get("hits", []),
            "tools_used": ["dish_details", "review_analysis", "dietary_allergen", "rag_evidence", "dish_availability"],
            "actions": ["view_details", "add_to_order", "show_more"],
        }

    def node_recommend(state: SmartDiningState) -> SmartDiningState:
        prefs = state.get("preferences") or {}
        q_lower = q.lower()
        strict_veg = bool(prefs.get("strict_dietary_filter") and prefs.get("dietary_preference") == "vegetarian") or prefs.get("is_veg") is True
        search_res = menu_search_tool(
            db,
            snap,
            query=q,
            is_veg=prefs.get("is_veg"),
            strict_dietary_filter=bool(prefs.get("strict_dietary_filter")),
            dietary_preference=prefs.get("dietary_preference"),
            spice_max=prefs.get("spice_max"),
            budget_min=prefs.get("budget_min"),
            budget_max=prefs.get("budget_max"),
            meal_type=prefs.get("meal_type"),
            cuisines=prefs.get("cuisines"),
            taste_preferences=prefs.get("taste_preferences"),
            avoid_ingredients=prefs.get("avoid_ingredients"),
            disliked_foods=prefs.get("disliked_foods"),
            favourite_dishes=prefs.get("favourite_dishes"),
            available_only=True,
        )
        candidate_cards = search_res.get("dishes") or []
        eligible_ids = [c["id"] for c in candidate_cards]
        rag = rag_evidence_retrieval_tool(
            db,
            snap,
            question=q,
            eligible_dish_ids=eligible_ids,
            strict_vegetarian=strict_veg,
            q_vec=_get_q_vec(),
            top_k=6,
        )
        avail = dish_availability_tool(db, snap, dish_ids=eligible_ids)
        avail_map = avail.get("availability") or {}
        approved_set = set(eligible_ids)
        all_approved = [
            c for c in candidate_cards
            if c["id"] in approved_set
            and avail_map.get(c["id"], {}).get("is_available")
            and (not strict_veg or c.get("dietary_classification") in ("vegetarian", "vegan"))
        ]

        # Support follow-up comparison / popularity / rotation on matching dishes
        if any(k in q_lower for k in ("cheapest", "cheaper", "lowest price", "least expensive")):
            all_approved.sort(key=lambda c: float(str(c.get("price_text", "0")).replace(rest.currency_symbol, "").strip() or 0))
        elif any(k in q_lower for k in ("most popular", "popular", "top rated", "best rated", "highest rated")):
            all_rev = (customer_review_analysis_tool(db, snap, dish_ids=[c["id"] for c in all_approved]).get("dish_feedback") or {})
            all_approved.sort(
                key=lambda c: (
                    float((all_rev.get(c["id"]) or {}).get("average_rating") or 0),
                    int((all_rev.get(c["id"]) or {}).get("review_count") or 0),
                ),
                reverse=True,
            )
        elif any(k in q_lower for k in ("least spicy", "mildest")):
            spice_rank = {"mild": 0, "mild-medium": 1, "medium": 2, "medium-hot": 3, "hot": 4}
            all_approved.sort(key=lambda c: spice_rank.get((c.get("spice_level") or "medium").lower(), 2))
        elif any(k in q_lower for k in ("different", "other option", "something else")) and len(all_approved) > 3:
            prev_ids = set((state.get("last_recommendations") or [])[:3])
            rotated = [c for c in all_approved if c["id"] not in prev_ids]
            if rotated:
                all_approved = rotated + [c for c in all_approved if c["id"] in prev_ids]

        top_cards = all_approved[:3]
        rev_res = customer_review_analysis_tool(db, snap, dish_ids=[c["id"] for c in top_cards])
        rev_map = rev_res.get("dish_feedback") or {}
        for c in top_cards:
            c["feedback"] = rev_map.get(c["id"], {})
            c["recommendation_reason"] = _build_reason(c, prefs)

        if not top_cards:
            ans = (
                "I couldn't find any verified vegetarian dishes matching your preferences in this restaurant's current menu. "
                "Would you like to explore other vegetarian options or adjust your preferences?"
                if strict_veg
                else "I couldn't find an available dish matching all of those filters on this restaurant's menu. "
                "Would you like me to relax the budget or spice filter and show other options?"
            )
            return {
                **state,
                "stage": "recommending",
                "pending_question_key": None,
                "last_recommendations": [],
                "answer": ans,
                "structured": {"layout": "insufficient", "heading": "No Exact Match", "summary": ans, "dishes": [], "total_matches": 0, "has_more": False},
                "sources": [],
                "evidence": rag.get("hits", []),
                "tools_used": ["menu_search", "rag_evidence", "dish_availability"],
                "actions": ["reset_preferences", "show_menu"],
            }

        ans = _build_explanation(rest.name, rest.currency_symbol or "₹", prefs, top_cards, len(all_approved))
        return {
            **state,
            "stage": "recommending",
            "pending_question_key": None,
            "last_recommendations": [c["id"] for c in all_approved],
            "answer": sanitize_output_text(ans),
            "structured": {
                "layout": "multi_dish",
                "heading": f"Top {len(top_cards)} Picks · {rest.name}",
                "summary": ans,
                "dishes": top_cards,
                "total_matches": len(all_approved),
                "has_more": len(all_approved) > 3,
            },
            "sources": [f"{h['chunk_type']}:{h['dish_id']}" for h in rag.get("hits", [])],
            "evidence": rag.get("hits", []),
            "tools_used": ["menu_search", "rag_evidence", "review_analysis", "dish_availability"],
            "actions": ["view_details", "ask_about_dish", "add_to_order", "view_more"],
        }

    graph = StateGraph(SmartDiningState)
    graph.add_node("parse", node_parse)
    graph.add_node("ask_question", node_ask_question)
    graph.add_node("dish_followup", node_dish_followup)
    graph.add_node("recommend", node_recommend)
    graph.set_entry_point("parse")
    graph.add_conditional_edges(
        "parse",
        lambda s: s.get("route", "recommend"),
        {
            "ask_question": "ask_question",
            "dish_followup": "dish_followup",
            "recommend": "recommend",
            "checklist_gate": END,
            "blocked": END,
            "insufficient": END,
            "nutrition": END,
            "off_topic": END,
        },
    )
    graph.add_edge("ask_question", END)
    graph.add_edge("dish_followup", END)
    graph.add_edge("recommend", END)

    compiled = graph.compile()
    return compiled.invoke(state_in)


def _serialize_session(sess: SmartDiningSession, rest_name: str, extra: dict[str, Any] | None = None) -> dict[str, Any]:
    payload = {
        "session_id": sess.id,
        "restaurant_id": sess.restaurant_id,
        "restaurant_name": rest_name,
        "language": getattr(sess, "language_code", "en") or "en",
        "stage": sess.stage,
        "channel": sess.channel,
        "pending_question_key": sess.pending_question_key,
        "preferences": sess.preferences or {},
        "skipped_questions": sess.skipped_questions or [],
        "conversation_history": sess.conversation_history or [],
        "last_recommendations": sess.last_recommendations or [],
    }
    if extra:
        payload.update(extra)
    return payload


def start_smart_dining_session(
    db: Session,
    restaurant_id_or_slug: str,
    channel: str = "text",
    language: str | None = None,
) -> dict[str, Any]:
    from backend.services.i18n_service import get_smart_dining_strings, normalize_language_code

    snap = resolve_snapshot(db, restaurant_id_or_slug)
    if not snap:
        raise ValueError("Restaurant not found.")
    rest: Restaurant = snap["rest"]
    target_lang = normalize_language_code(language)
    strings = get_smart_dining_strings(target_lang)
    greeting = strings["greeting"].format(restaurant_name=rest.name)
    q_prompt, q_replies = strings["questions"]["is_veg"]
    sess = SmartDiningSession(
        id=f"sd_{uuid.uuid4().hex[:14]}",
        restaurant_id=rest.id,
        stage="greeting",
        channel=channel,
        language_code=target_lang,
        pending_question_key="is_veg",
        preferences={},
        skipped_questions=[],
        conversation_history=[{"role": "assistant", "content": greeting, "channel": channel}],
        last_recommendations=[],
    )
    db.add(sess)
    db.commit()
    db.refresh(sess)
    return _serialize_session(
        sess,
        rest.name,
        {
            "answer": greeting,
            "voice_text": greeting,
            "next_question": {
                "key": "is_veg",
                "prompt": q_prompt,
                "quick_replies": q_replies,
            },
            "structured": {"layout": "greeting", "heading": rest.name, "summary": greeting, "dishes": []},
            "sources": [],
            "evidence": [],
            "tools_used": [],
            "actions": ["start_preferences", "show_menu", "dismiss"],
        },
    )


def get_or_create_session(db: Session, session_id: str | None, restaurant_id_or_slug: str, channel: str = "text") -> tuple[SmartDiningSession, dict[str, Any]]:
    snap = resolve_snapshot(db, restaurant_id_or_slug)
    if not snap:
        raise ValueError("Restaurant not found.")
    rest: Restaurant = snap["rest"]

    sess = None
    if session_id:
        sess = (
            db.query(SmartDiningSession)
            .filter(SmartDiningSession.id == session_id, SmartDiningSession.restaurant_id == rest.id)
            .first()
        )
    if not sess:
        sess = SmartDiningSession(
            id=session_id or f"sd_{uuid.uuid4().hex[:14]}",
            restaurant_id=rest.id,
            stage="greeting",
            channel=channel,
            pending_question_key=None,
            preferences={},
            skipped_questions=[],
            conversation_history=[],
            last_recommendations=[],
        )
        db.add(sess)
        db.commit()
        db.refresh(sess)
    return sess, snap


def process_smart_dining_turn(
    db: Session,
    restaurant_id_or_slug: str,
    message: str,
    session_id: str | None = None,
    channel: str = "text",
    selected_dish_id: str | None = None,
    language: str | None = None,
) -> dict[str, Any]:
    from backend.services.i18n_service import (
        detect_language,
        get_smart_dining_strings,
        localize_response,
        translate_query_to_english,
    )

    sess, snap = get_or_create_session(db, session_id, restaurant_id_or_slug, channel=channel)
    rest: Restaurant = snap["rest"]

    target_lang = detect_language(message, preferred_language=language or getattr(sess, "language_code", "en"))
    sess.language_code = target_lang
    en_message = translate_query_to_english(message, target_lang) if target_lang != "en" else message

    from backend.agents.autonomous_waiter import _detect_waiter_intent, _run_waiter_turn_core
    waiter_intent = _detect_waiter_intent(en_message, sess)
    if waiter_intent != "rag_or_chat":
        w_out = _run_waiter_turn_core(db, snap, sess, en_message)
        answer = w_out.get("answer", INSUFFICIENT_MSG)
        if target_lang != "en" and answer:
            answer = localize_response(answer, target_lang)
        history = list(sess.conversation_history or [])
        history.append({"role": "user", "content": message, "channel": channel})
        history.append({"role": "assistant", "content": answer, "channel": channel})
        sess.conversation_history = history[-30:]
        sess.channel = channel
        db.commit()
        db.refresh(sess)
        return _serialize_session(
            sess,
            rest.name,
            {
                "answer": answer,
                "voice_text": answer,
                "intent": w_out.get("intent"),
                "proposed_meal": w_out.get("proposed_meal"),
                "cart": w_out.get("cart"),
                "requires_confirmation": w_out.get("requires_confirmation", False),
                "next_question": None,
                "structured": {"layout": "multi_dish", "heading": rest.name, "summary": answer, "dishes": []},
                "sources": w_out.get("sources") or [],
                "evidence": w_out.get("evidence") or [],
                "tools_used": w_out.get("tools_used") or [],
                "actions": w_out.get("actions") or [],
                "mode": "autonomous_waiter",
            },
        )

    history = list(sess.conversation_history or [])
    history.append({"role": "user", "content": message, "channel": channel})

    out = _run_orchestrator_turn(
        db,
        snap,
        {
            "restaurant_id": rest.id,
            "restaurant_name": rest.name,
            "currency_symbol": rest.currency_symbol or "₹",
            "session_id": sess.id,
            "channel": channel,
            "user_message": en_message or message,
            "selected_dish_id": selected_dish_id,
            "preferences": dict(sess.preferences or {}),
            "skipped_questions": list(sess.skipped_questions or []),
            "pending_question_key": sess.pending_question_key,
            "conversation_history": history,
            "last_recommendations": list(sess.last_recommendations or []),
        },
    )

    answer = out.get("answer", INSUFFICIENT_MSG)
    if target_lang != "en" and answer:
        answer = localize_response(answer, target_lang)

    next_q = out.get("next_question")
    if isinstance(next_q, dict) and target_lang != "en":
        q_key = next_q.get("key")
        strings = get_smart_dining_strings(target_lang)
        if q_key in strings["questions"]:
            q_prompt, q_replies = strings["questions"][q_key]
            next_q = {"key": q_key, "prompt": q_prompt, "quick_replies": q_replies}

    structured = out.get("structured") or {"layout": "multi_dish", "heading": rest.name, "summary": answer, "dishes": []}
    if isinstance(structured, dict) and target_lang != "en" and structured.get("summary"):
        structured = {**structured, "summary": answer}

    history.append({"role": "assistant", "content": answer, "channel": channel})

    sess.stage = out.get("stage", "follow_up")
    sess.channel = channel
    sess.pending_question_key = out.get("pending_question_key")
    sess.preferences = out.get("preferences") or {}
    sess.conversation_history = history[-30:]
    sess.last_recommendations = out.get("last_recommendations") or []
    db.commit()
    db.refresh(sess)

    return _serialize_session(
        sess,
        rest.name,
        {
            "answer": answer,
            "voice_text": answer,
            "next_question": next_q,
            "structured": structured,
            "sources": out.get("sources") or [],
            "evidence": out.get("evidence") or [],
            "tools_used": out.get("tools_used") or [],
            "actions": out.get("actions") or [],
            "mode": "smart_dining_langgraph",
        },
    )


def skip_smart_dining_turn(db: Session, session_id: str, restaurant_id_or_slug: str) -> dict[str, Any]:
    sess, snap = get_or_create_session(db, session_id, restaurant_id_or_slug)
    rest: Restaurant = snap["rest"]
    skipped = list(sess.skipped_questions or [])
    if sess.pending_question_key and sess.pending_question_key not in skipped:
        skipped.append(sess.pending_question_key)
    sess.skipped_questions = skipped
    sess.pending_question_key = None
    db.commit()

    next_q = _pick_next_question(sess.preferences or {}, skipped)
    if next_q is None:
        return process_smart_dining_turn(db, rest.id, "Please recommend dishes now", session_id=sess.id, channel=sess.channel)

    sess.pending_question_key = next_q["key"]
    sess.stage = "gathering_preferences"
    history = list(sess.conversation_history or [])
    history.append({"role": "assistant", "content": next_q["prompt"], "channel": sess.channel})
    sess.conversation_history = history[-30:]
    db.commit()
    db.refresh(sess)
    return _serialize_session(
        sess,
        rest.name,
        {
            "answer": next_q["prompt"],
            "voice_text": next_q["prompt"],
            "next_question": next_q,
            "structured": {"layout": "question", "heading": "Smart Dining Preferences", "summary": next_q["prompt"], "dishes": []},
            "sources": [],
            "evidence": [],
            "tools_used": [],
            "actions": ["skip_question", "recommend_now"],
        },
    )


def reset_smart_dining_session(db: Session, session_id: str, restaurant_id_or_slug: str) -> dict[str, Any]:
    sess, snap = get_or_create_session(db, session_id, restaurant_id_or_slug)
    rest: Restaurant = snap["rest"]
    greeting = GREETING_TEXT.format(restaurant_name=rest.name)
    sess.stage = "greeting"
    sess.pending_question_key = "is_veg"
    sess.preferences = {}
    sess.skipped_questions = []
    sess.last_recommendations = []
    sess.conversation_history = [{"role": "assistant", "content": greeting, "channel": sess.channel}]
    db.commit()
    db.refresh(sess)
    return _serialize_session(
        sess,
        rest.name,
        {
            "answer": greeting,
            "voice_text": greeting,
            "next_question": {"key": "is_veg", "prompt": QUESTION_CATALOG[0][1], "quick_replies": QUESTION_CATALOG[0][2]},
            "structured": {"layout": "greeting", "heading": rest.name, "summary": greeting, "dishes": []},
            "sources": [],
            "evidence": [],
            "tools_used": [],
            "actions": ["start_preferences", "show_menu"],
        },
    )


_BUDGET_RANGE_MAP: dict[str, tuple[int | None, int | None]] = {
    "below_150": (None, 150),
    "150_300": (150, 300),
    "300_500": (300, 500),
    "500_800": (500, 800),
    "above_800": (800, None),
    "no_limit": (None, None),
}


def submit_checklist_preferences(
    db: Session,
    restaurant_id_or_slug: str,
    checklist: dict[str, Any],
    session_id: str | None = None,
    channel: str = "text",
) -> dict[str, Any]:
    sess, snap = get_or_create_session(db, session_id, restaurant_id_or_slug, channel=channel)
    rest: Restaurant = snap["rest"]

    food_pref = str(checklist.get("food_preference") or "no_preference").lower().strip()
    if food_pref == "vegetarian":
        is_veg: bool | None = True
        diet_pref = "vegetarian"
        strict_filter = True
        excluded = ["non_vegetarian", "eggetarian", "unknown"]
    elif food_pref == "non_vegetarian":
        is_veg = False
        diet_pref = "non_vegetarian"
        strict_filter = False
        excluded = []
    else:
        is_veg = None
        diet_pref = food_pref
        strict_filter = False
        excluded = []

    b_range = str(checklist.get("budget_range") or "no_limit").lower().strip()
    b_min, b_max = _BUDGET_RANGE_MAP.get(b_range, (None, None))
    if checklist.get("budget_max") is not None:
        b_max = int(checklist["budget_max"])

    allergies = [
        str(a).strip().lower()
        for a in (checklist.get("allergies") or [])
        if str(a).strip() and str(a).strip().lower() not in ("no known allergies", "not sure", "none")
    ]
    avoid_list = list(allergies)
    for raw_av in (checklist.get("avoid_ingredients") or []):
        val = str(raw_av).strip().lower()
        if val and val not in avoid_list:
            avoid_list.append(val)

    disliked = [str(x).strip().lower() for x in (checklist.get("disliked_foods") or []) if str(x).strip()]
    favs = [str(x).strip().lower() for x in (checklist.get("favourite_dishes") or []) if str(x).strip()]

    prefs: dict[str, Any] = {
        "checklist_completed": True,
        "food_preference": food_pref,
        "is_veg": is_veg,
        "dietary_preference": diet_pref,
        "strict_dietary_filter": strict_filter,
        "excluded_categories": excluded,
        "spice_max": str(checklist.get("spice_preference") or "").strip().lower().replace(" ", "_") or None,
        "budget_range": b_range,
        "budget_min": b_min,
        "budget_max": b_max,
        "cuisines": [str(c).strip() for c in (checklist.get("cuisines") or []) if str(c).strip()],
        "meal_type": str(checklist.get("meal_preference") or "no_preference").strip().lower().replace(" ", "_"),
        "taste_preferences": [str(t).strip() for t in (checklist.get("taste_preferences") or []) if str(t).strip()],
        "allergies": allergies,
        "avoid_ingredients": avoid_list,
        "disliked_foods": disliked,
        "favourite_dishes": favs,
        "instructions": str(checklist.get("instructions") or "").strip(),
    }

    sess.preferences = prefs
    sess.stage = "recommending"
    sess.pending_question_key = None
    db.commit()

    # Run recommendation directly via the orchestrator using the saved checklist preferences
    summary_prompt = "Recommend dishes matching my completed dining preference checklist."
    out = _run_orchestrator_turn(
        db,
        snap,
        {
            "restaurant_id": rest.id,
            "restaurant_name": rest.name,
            "currency_symbol": rest.currency_symbol or "₹",
            "session_id": sess.id,
            "channel": channel,
            "user_message": summary_prompt,
            "selected_dish_id": None,
            "preferences": prefs,
            "skipped_questions": [],
            "pending_question_key": None,
            "conversation_history": list(sess.conversation_history or []),
            "last_recommendations": [],
        },
    )
    answer = out.get("answer", INSUFFICIENT_MSG)
    history = list(sess.conversation_history or [])
    history.append({"role": "assistant", "content": answer, "channel": channel})
    sess.conversation_history = history[-30:]
    sess.last_recommendations = out.get("last_recommendations") or []
    db.commit()
    db.refresh(sess)

    return _serialize_session(
        sess,
        rest.name,
        {
            "answer": answer,
            "voice_text": answer,
            "checklist_completed": True,
            "next_question": None,
            "structured": out.get("structured") or {"layout": "multi_dish", "heading": rest.name, "summary": answer, "dishes": []},
            "sources": out.get("sources") or [],
            "evidence": out.get("evidence") or [],
            "tools_used": out.get("tools_used") or [],
            "actions": out.get("actions") or [],
            "mode": "smart_dining_checklist",
        },
    )


def get_view_more_dishes(
    db: Session,
    restaurant_id_or_slug: str,
    session_id: str | None = None,
    search: str = "",
    category: str = "",
    sort_by: str = "recommended",
    page: int = 1,
    page_size: int = 24,
) -> dict[str, Any]:
    snap = resolve_snapshot(db, restaurant_id_or_slug)
    if not snap:
        raise ValueError("Restaurant not found.")
    rest: Restaurant = snap["rest"]

    prefs: dict[str, Any] = {}
    if session_id:
        sess = (
            db.query(SmartDiningSession)
            .filter(SmartDiningSession.id == session_id, SmartDiningSession.restaurant_id == rest.id)
            .first()
        )
        if sess:
            prefs = dict(sess.preferences or {})

    strict_veg = bool(prefs.get("strict_dietary_filter") and prefs.get("dietary_preference") == "vegetarian") or prefs.get("is_veg") is True
    search_res = menu_search_tool(
        db,
        snap,
        query=search or "",
        is_veg=prefs.get("is_veg"),
        strict_dietary_filter=bool(prefs.get("strict_dietary_filter")),
        dietary_preference=prefs.get("dietary_preference"),
        spice_max=prefs.get("spice_max"),
        budget_min=prefs.get("budget_min"),
        budget_max=prefs.get("budget_max"),
        meal_type=prefs.get("meal_type"),
        cuisines=prefs.get("cuisines"),
        taste_preferences=prefs.get("taste_preferences"),
        avoid_ingredients=prefs.get("avoid_ingredients"),
        disliked_foods=prefs.get("disliked_foods"),
        favourite_dishes=prefs.get("favourite_dishes"),
        available_only=True,
    )
    all_cards = [
        c for c in (search_res.get("dishes") or [])
        if not strict_veg or c.get("dietary_classification") in ("vegetarian", "vegan")
    ]
    categories = sorted({c.get("category", "Menu") for c in all_cards})

    if category and category.lower() != "all":
        all_cards = [c for c in all_cards if c.get("category", "").lower() == category.lower()]
    if search:
        s_low = search.lower().strip()
        all_cards = [
            c for c in all_cards
            if s_low in c.get("name", "").lower()
            or s_low in c.get("description", "").lower()
            or s_low in " ".join(c.get("ingredients") or []).lower()
        ]

    if sort_by == "price_asc":
        all_cards.sort(key=lambda c: float(str(c.get("price_text", "0")).replace(rest.currency_symbol, "").strip() or 0))
    elif sort_by == "price_desc":
        all_cards.sort(key=lambda c: float(str(c.get("price_text", "0")).replace(rest.currency_symbol, "").strip() or 0), reverse=True)

    total = len(all_cards)
    p = max(1, page)
    ps = max(1, min(page_size, 100))
    start = (p - 1) * ps
    return {
        "restaurant_id": rest.id,
        "restaurant_name": rest.name,
        "preferences": prefs,
        "categories": categories,
        "total": total,
        "page": p,
        "page_size": ps,
        "dishes": all_cards[start: start + ps],
    }
