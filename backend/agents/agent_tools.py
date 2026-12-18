from __future__ import annotations

from decimal import Decimal
from typing import Any
from sqlalchemy.orm import Session

from backend.models import Dish, DishReview, Order, Restaurant, SmartDiningSession
from backend.services.rag_service import (
    COLLECTION_NAME,
    _build_dish_feedback,
    _dish_to_structured_card,
    _embed_texts,
    _load_restaurant_snapshot,
    _match_dish_in_question,
    _query_collection_hits,
    _tokenize,
    get_collection,
    sync_live_restaurant_chunks,
)

ALL_TOOL_NAMES = (
    "menu_search",
    "filter_by_budget_and_diet",
    "dish_details",
    "rag_evidence",
    "review_analysis",
    "dietary_allergen",
    "dish_availability",
    "calculate_cart_total",
    "add_to_cart",
    "get_cart",
    "update_cart",
    "get_order_status",
)


def resolve_snapshot(db: Session, restaurant_id_or_slug: str) -> dict[str, Any] | None:
    """Reuse existing RAG snapshot loader with strict restaurant isolation."""
    return _load_restaurant_snapshot(db, restaurant_id_or_slug)


_NON_VEG_INGREDIENT_TERMS = (
    "chicken", "mutton", "lamb", "goat", "beef", "pork", "fish",
    "prawn", "shrimp", "seafood", "meat", "broth", "stock", "gelatin",
    "egg", "eggs",
)


def _is_verified_vegetarian_dish(d: Dish) -> bool:
    """Strict vegetarian check: verified classification + non-empty safe ingredients."""
    dc = (getattr(d, "dietary_classification", None) or "unknown").lower()
    if dc not in ("vegetarian", "vegan") or not d.is_veg:
        return False
    ingredients = list(d.ingredients or [])
    if not ingredients:
        return False
    blob = " ".join(ingredients + list(d.allergens or []) + [d.prep_method or ""]).lower()
    if any(term in blob for term in _NON_VEG_INGREDIENT_TERMS):
        return False
    return True


def _matches_cuisines(cat_lower: str, hay: str, cuisines: list[str]) -> bool:
    clean = [c.strip().lower() for c in cuisines if c and c.strip() and c.strip().lower() not in ("no preference", "no_preference", "any")]
    if not clean:
        return True
    for c in clean:
        if c == "north indian" and any(k in cat_lower or k in hay for k in ("biryani", "starter", "main course", "bread", "naan", "paneer", "dal", "tandoor", "makhani", "rogan", "kulcha")):
            return True
        if c == "south indian" and any(k in cat_lower or k in hay for k in ("south indian", "dosa", "idli", "vada", "sambar", "malabar", "guntur", "hyderabadi")):
            return True
        if c in ("chinese", "indo-chinese") and any(k in cat_lower or k in hay for k in ("indo-chinese", "rice & noodles", "hakka", "manchurian", "chilli paneer", "fried rice")):
            return True
        if c in cat_lower or c in hay:
            return True
    return False


def _matches_meal_pref(cat_lower: str, hay: str, meal_pref: str | None) -> bool:
    if not meal_pref:
        return True
    mt = meal_pref.strip().lower().replace(" ", "_")
    if mt in ("no_preference", "no preference", ""):
        return True
    if mt == "breakfast":
        return any(k in cat_lower or k in hay for k in ("south indian", "dosa", "idli", "vada", "paratha", "roti", "bread"))
    if mt in ("lunch", "dinner", "full_meal", "filling"):
        return any(k in cat_lower for k in ("biryani", "main", "rice", "south indian", "seafood"))
    if mt in ("snacks", "starters", "light"):
        return any(k in cat_lower for k in ("starter", "indo-chinese", "bread", "dessert", "beverage"))
    if mt in ("desserts", "dessert"):
        return "dessert" in cat_lower
    return mt in cat_lower or mt in hay


def menu_search_tool(
    db: Session,
    snap: dict[str, Any],
    query: str = "",
    is_veg: bool | None = None,
    strict_dietary_filter: bool = False,
    dietary_preference: str | None = None,
    spice_max: str | None = None,
    budget_min: float | None = None,
    budget_max: float | None = None,
    meal_type: str | None = None,
    cuisine: str | None = None,
    cuisines: list[str] | None = None,
    taste_preferences: list[str] | None = None,
    avoid_ingredients: list[str] | None = None,
    disliked_foods: list[str] | None = None,
    favourite_dishes: list[str] | None = None,
    available_only: bool = True,
) -> dict[str, Any]:
    """Tool 1: Search dishes in the active restaurant only."""
    rest: Restaurant = snap["rest"]
    cat_map: dict[str, str] = snap["cat_map"]
    dishes: list[Dish] = snap["dishes"]
    reviews_by_dish: dict[str, list[DishReview]] = snap["reviews_by_dish"]

    not_spicy_set = {"mild"}
    mild_set = {"mild", "mild-medium"}
    med_set = {"mild", "mild-medium", "medium"}
    spicy_set = {"medium", "medium-hot", "hot"}
    very_spicy_set = {"medium-hot", "hot"}
    avoid_lower = [a.strip().lower() for a in (avoid_ingredients or []) if a and a.strip()]
    dislike_lower = [x.strip().lower() for x in (disliked_foods or []) if x and x.strip()]
    fav_lower = [x.strip().lower() for x in (favourite_dishes or []) if x and x.strip()]
    taste_lower = [t.strip().lower() for t in (taste_preferences or []) if t and t.strip() and "no preference" not in t.lower()]
    q_tokens = _tokenize(query)
    wants_strict_veg = bool(is_veg is True or dietary_preference in ("vegetarian", "vegan") or (strict_dietary_filter and is_veg is True))

    matched: list[tuple[float, Dish]] = []
    for d in dishes:
        if available_only and not d.is_available:
            continue
        if wants_strict_veg:
            if not _is_verified_vegetarian_dish(d):
                continue
        elif is_veg is False and d.is_veg:
            continue

        price_val = float(d.price)
        if budget_min is not None and price_val < float(budget_min):
            continue
        if budget_max is not None and price_val > float(budget_max):
            continue

        sl = (d.spice_level or "").lower()
        sp = (spice_max or "").lower().replace(" ", "_")
        if sp == "not_spicy" and sl not in not_spicy_set:
            continue
        if sp == "mild" and sl not in mild_set:
            continue
        if sp == "medium" and sl not in med_set:
            continue
        if sp == "spicy" and sl not in spicy_set:
            continue
        if sp == "very_spicy" and sl not in very_spicy_set:
            continue

        cat_name = cat_map.get(d.category_id, "")
        cat_lower = cat_name.lower()
        hay = f"{d.name} {cat_name} {d.short_desc} {d.detailed_desc} {' '.join(d.ingredients or [])}".lower()

        if not _matches_meal_pref(cat_lower, hay, meal_type):
            continue
        if cuisines and not _matches_cuisines(cat_lower, hay, cuisines):
            continue
        if cuisine and cuisine.lower() not in hay:
            continue

        ing_all_blob = f"{d.name} {' '.join(d.ingredients or [])} {' '.join(d.allergens or [])}".lower()
        if avoid_lower and any(av in ing_all_blob for av in avoid_lower):
            continue
        if dislike_lower and any(dl in ing_all_blob for dl in dislike_lower):
            continue

        score = float(sum(1 for tok in q_tokens if tok in hay))
        if d.is_featured:
            score += 0.5
        if taste_lower:
            score += sum(1.0 for t in taste_lower if t.replace("_", " ") in hay)
        if fav_lower:
            score += sum(2.0 for fv in fav_lower if fv in hay)
        revs = reviews_by_dish.get(d.id, [])
        if revs:
            nums = [r.overall_rating for r in revs if r.overall_rating is not None]
            if nums:
                score += (sum(nums) / len(nums)) * 0.25
        matched.append((score, d))

    matched.sort(key=lambda item: (-item[0], item[1].sort_order))
    selected = [d for _, d in matched]

    cards = [
        _dish_to_structured_card(
            d,
            cat_map.get(d.category_id, "Menu"),
            rest.currency_symbol,
            reviews_by_dish.get(d.id, []),
            include_feedback=False,
        )
        for d in selected
    ]
    return {"tool": "menu_search", "restaurant_id": rest.id, "count": len(cards), "dishes": cards}


def dish_details_tool(
    db: Session,
    snap: dict[str, Any],
    dish_id: str | None = None,
    question: str = "",
) -> dict[str, Any]:
    """Tool 2: Retrieve exact PostgreSQL details for a target dish in the active restaurant."""
    rest: Restaurant = snap["rest"]
    cat_map: dict[str, str] = snap["cat_map"]
    dishes: list[Dish] = snap["dishes"]
    dish_map: dict[str, Dish] = snap["dish_map"]
    reviews_by_dish: dict[str, list[DishReview]] = snap["reviews_by_dish"]

    target = _match_dish_in_question(question, dishes) if question else None
    if target is None and dish_id and dish_id in dish_map:
        target = dish_map[dish_id]

    if not target:
        return {"tool": "dish_details", "found": False, "dish": None}

    card = _dish_to_structured_card(
        target,
        cat_map.get(target.category_id, "Menu"),
        rest.currency_symbol,
        reviews_by_dish.get(target.id, []),
        include_feedback=False,
    )
    return {"tool": "dish_details", "found": True, "dish": card}


def rag_evidence_retrieval_tool(
    db: Session,
    snap: dict[str, Any],
    question: str,
    dish_id: str | None = None,
    eligible_dish_ids: list[str] | None = None,
    strict_vegetarian: bool = False,
    q_vec: list[float] | None = None,
    top_k: int = 5,
) -> dict[str, Any]:
    """Tool 3: Query the existing ChromaDB collection (strict restaurant_id + dietary isolation)."""
    rest: Restaurant = snap["rest"]
    try:
        from backend.services.rag_service import _chroma_lock, _embed_lock
        if not _chroma_lock.acquire(timeout=3.0):
            return {"tool": "rag_evidence", "collection": COLLECTION_NAME, "count": 0, "matches": [], "notice": "warm_up_in_progress"}
        try:
            collection, _, _ = get_collection()
            if collection.count() == 0:
                sync_live_restaurant_chunks(db, rest.id, snapshot=snap)
            if q_vec is not None:
                vec = q_vec
            else:
                if not _embed_lock.acquire(timeout=3.0):
                    return {"tool": "rag_evidence", "collection": COLLECTION_NAME, "count": 0, "matches": [], "notice": "warm_up_in_progress"}
                try:
                    vec = _embed_texts([question])[0]
                finally:
                    _embed_lock.release()
            filters: list[dict[str, Any]] = [{"restaurant_id": rest.id}]
            if dish_id:
                filters.append({"dish_id": dish_id})
            if strict_vegetarian:
                filters.append({"is_veg": True})
            where: dict[str, Any] = {"$and": filters} if len(filters) > 1 else filters[0]
            hits = _query_collection_hits(
                db, rest.id, collection, vec, where, n_results=top_k, question_text=question
            )
        finally:
            _chroma_lock.release()
        if eligible_dish_ids is not None:
            allowed = set(eligible_dish_ids)
            hits = [h for h in hits if (h.get("metadata") or {}).get("dish_id") in allowed]
        return {
            "tool": "rag_evidence",
            "collection": COLLECTION_NAME,
            "count": len(hits),
            "matches": hits,
        }
    except Exception as exc:
        return {
            "tool": "rag_evidence",
            "collection": COLLECTION_NAME,
            "count": 0,
            "matches": [],
            "error": f"{type(exc).__name__}: {exc}",
        }


def customer_review_analysis_tool(
    db: Session,
    snap: dict[str, Any],
    dish_ids: list[str] | None = None,
) -> dict[str, Any]:
    """Tool 4: Summarize approved customer reviews from PostgreSQL without fabricating feedback."""
    dishes: list[Dish] = snap["dishes"]
    dish_map: dict[str, Dish] = snap["dish_map"]
    reviews_by_dish: dict[str, list[DishReview]] = snap["reviews_by_dish"]

    targets: list[Dish] = []
    if dish_ids:
        targets = [dish_map[did] for did in dish_ids if did in dish_map]
    else:
        targets = [d for d in dishes if reviews_by_dish.get(d.id)]

    analyses: dict[str, dict[str, Any]] = {}
    for d in targets:
        analyses[d.id] = _build_dish_feedback(reviews_by_dish.get(d.id, []))

    return {"tool": "review_analysis", "dish_feedback": analyses}


def dietary_allergen_verification_tool(
    db: Session,
    snap: dict[str, Any],
    dish_ids: list[str] | None = None,
    question: str = "",
) -> dict[str, Any]:
    """Tool 5: Verify dietary suitability, ingredients, and allergen uncertainty."""
    dishes: list[Dish] = snap["dishes"]
    dish_map: dict[str, Dish] = snap["dish_map"]
    targets = [dish_map[did] for did in dish_ids if did in dish_map] if dish_ids else dishes

    q_lower = question.lower()
    asked_allergens: list[str] = []
    for key, terms in (
        ("dairy", ("dairy", "milk", "paneer", "ghee", "butter", "yoghurt", "cream")),
        ("nuts", ("nut", "nuts", "peanut", "peanuts", "cashew", "almond", "pistachio")),
        ("gluten", ("gluten", "wheat")),
        ("shellfish", ("shellfish", "prawn")),
    ):
        if any(t in q_lower for t in terms):
            asked_allergens.append(key)

    checks: list[dict[str, Any]] = []
    for d in targets:
        allergens = list(d.allergens or [])
        ingredients = list(d.ingredients or [])
        blob = " ".join(allergens + ingredients).lower()
        confirmed_hits = [k for k in asked_allergens if k in blob or (k == "nuts" and any(n in blob for n in ("cashew", "almond", "pistachio", "peanut")))]
        uncertain = bool(asked_allergens) and not confirmed_hits
        checks.append(
            {
                "dish_id": d.id,
                "dish_name": d.name,
                "is_veg": bool(d.is_veg),
                "dietary_suitability": list(d.dietary_suitability or []),
                "ingredients": ingredients,
                "confirmed_allergens": allergens,
                "matched_query_allergens": confirmed_hits,
                "uncertain_for_asked_allergen": uncertain,
                "staff_notice": "Please confirm severe allergies or cross-contact risk with restaurant staff.",
            }
        )

    return {"tool": "dietary_allergen", "asked_allergens": asked_allergens, "checks": checks}


def dish_availability_tool(
    db: Session,
    snap: dict[str, Any],
    dish_ids: list[str] | None = None,
) -> dict[str, Any]:
    """Tool 6: Verify live orderable availability from PostgreSQL."""
    dishes: list[Dish] = snap["dishes"]
    dish_map: dict[str, Dish] = snap["dish_map"]
    targets = [dish_map[did] for did in dish_ids if did in dish_map] if dish_ids else dishes

    statuses = {
        d.id: {
            "dish_name": d.name,
            "is_available": bool(d.is_available),
            "unavailable_reason": d.unavailable_reason or "",
        }
        for d in targets
    }
    return {"tool": "dish_availability", "availability": statuses}


_ALLERGEN_SYNONYMS: dict[str, tuple[str, ...]] = {
    "nuts": ("nut", "nuts", "tree nut", "tree nuts", "cashew", "almond", "pistachio", "walnut", "hazelnut", "peanut", "peanuts"),
    "peanuts": ("peanut", "peanuts", "groundnut"),
    "dairy": ("dairy", "milk", "paneer", "ghee", "butter", "yoghurt", "yogurt", "cream", "cheese", "curd", "malai", "khoya", "condensed milk"),
    "gluten": ("gluten", "wheat", "maida", "atta", "flour", "naan", "roti", "paratha", "kulcha", "bread", "noodle", "noodles"),
    "soy": ("soy", "soya", "soybean", "tofu"),
    "shellfish": ("shellfish", "prawn", "prawns", "shrimp", "crab", "lobster"),
}


def evaluate_dish_allergen_safety(
    dish: Dish,
    requested_allergies: list[str] | None = None,
) -> dict[str, Any]:
    """Classify verified allergen presence, verified absence, unknown allergen info, and cross-contamination."""
    km = dict(getattr(dish, "knowledge_meta", None) or {})
    known_allergens = [str(a).strip() for a in (dish.allergens or km.get("known_allergens") or []) if str(a).strip()]
    ingredients = [str(i).strip() for i in (dish.ingredients or []) if str(i).strip()]
    verified_free = [str(x).strip().lower() for x in (km.get("verified_allergen_free") or []) if str(x).strip()]
    unknown_allergens = list(km.get("unknown_allergens") or [])
    cross_contam = str(km.get("cross_contamination") or "unknown").strip()

    blob = " ".join(known_allergens + ingredients).lower()
    req_list = [str(a).strip().lower() for a in (requested_allergies or []) if str(a).strip()]

    verified_present: list[str] = []
    verified_absent: list[str] = []
    unknown_info: list[str] = []

    for req in req_list:
        terms = _ALLERGEN_SYNONYMS.get(req, (req,))
        if any(t in blob for t in terms):
            verified_present.append(req)
        elif req in verified_free or f"{req}-free" in verified_free:
            verified_absent.append(req)
        else:
            unknown_info.append(req)

    cc_unknown = cross_contam.lower() in ("", "unknown", "unverified", "not_documented")
    if not known_allergens and not ingredients:
        unknown_info.extend([r for r in req_list if r not in unknown_info])

    return {
        "dish_id": dish.id,
        "dish_name": dish.name,
        "known_allergens": known_allergens,
        "verified_present": verified_present,
        "verified_absent": verified_absent,
        "unknown_allergen_info": unknown_info,
        "unknown_allergens_list": unknown_allergens,
        "cross_contamination_status": cross_contam,
        "unknown_cross_contamination": cc_unknown,
        "safe_to_exclude": bool(verified_present),
        "is_verified_safe": bool(req_list) and not verified_present and not unknown_info and not cc_unknown,
    }


def filter_by_budget_and_diet_tool(
    db: Session,
    snap: dict[str, Any],
    food_preference: str | None = None,
    dietary_restrictions: list[str] | None = None,
    allergy_restrictions: list[str] | None = None,
    budget_min: float | None = None,
    budget_max: float | None = None,
    spice_preference: str | None = None,
    meal_category: str | None = None,
    cuisine: str | None = None,
    avoid_ingredients: list[str] | None = None,
    available_only: bool = True,
) -> dict[str, Any]:
    """Tool 2: Apply strict database/service-layer dietary, allergen, spice, and budget filters."""
    fp = (food_preference or "").strip().lower()
    is_veg: bool | None = None
    strict_diet = False
    if fp in ("vegetarian", "veg", "vegan", "pure_veg", "pure veg"):
        is_veg = True
        strict_diet = True
    elif fp in ("non_vegetarian", "non-vegetarian", "non_veg", "non-veg"):
        is_veg = False

    base = menu_search_tool(
        db=db,
        snap=snap,
        is_veg=is_veg,
        strict_dietary_filter=strict_diet,
        dietary_preference=fp or None,
        spice_max=spice_preference,
        budget_min=budget_min,
        budget_max=budget_max,
        meal_type=meal_category,
        cuisine=cuisine,
        avoid_ingredients=avoid_ingredients,
        available_only=available_only,
    )

    dish_map: dict[str, Dish] = snap["dish_map"]
    allergies = list(allergy_restrictions or [])
    restrictions = [str(r).strip().lower() for r in (dietary_restrictions or []) if str(r).strip()]

    filtered_dishes: list[dict[str, Any]] = []
    excluded_allergen_dishes: list[str] = []
    disclosures: list[str] = []

    for card in base["dishes"]:
        d = dish_map.get(card["id"])
        if not d:
            continue
        if "vegan" in restrictions and (getattr(d, "dietary_classification", "") or "").lower() != "vegan":
            continue
        if allergies:
            eval_res = evaluate_dish_allergen_safety(d, allergies)
            if eval_res["safe_to_exclude"]:
                excluded_allergen_dishes.append(d.name)
                continue
            card = dict(card)
            card["allergen_safety"] = eval_res
            if eval_res["unknown_allergen_info"]:
                disclosures.append(
                    f"{d.name}: allergen info for {', '.join(eval_res['unknown_allergen_info'])} is not explicitly certified allergen-free."
                )
            if eval_res["unknown_cross_contamination"]:
                disclosures.append(
                    f"{d.name}: cross-contamination status is unknown; please verify with staff."
                )
        filtered_dishes.append(card)

    return {
        "tool": "filter_by_budget_and_diet",
        "restaurant_id": snap["rest"].id,
        "count": len(filtered_dishes),
        "dishes": filtered_dishes,
        "excluded_for_allergens": excluded_allergen_dishes,
        "safety_disclosures": list(dict.fromkeys(disclosures))[:6],
    }


def calculate_cart_total_tool(
    db: Session,
    snap: dict[str, Any],
    items: list[dict[str, Any]],
    people: int = 1,
) -> dict[str, Any]:
    """Tool 7: Calculate authoritative subtotal, tax, packaging fee, and grand total using Restaurant pricing."""
    rest: Restaurant = snap["rest"]
    dish_map: dict[str, Dish] = snap["dish_map"]

    subtotal = Decimal("0.00")
    line_items: list[dict[str, Any]] = []
    unavailable_items: list[str] = []

    for entry in items:
        dish_id = str(entry.get("dish_id") or entry.get("id") or "").strip()
        qty = max(1, int(entry.get("quantity") or 1))
        dish = dish_map.get(dish_id)
        if not dish:
            continue
        if not dish.is_available:
            unavailable_items.append(dish.name)
        unit_price = Decimal(str(dish.price)).quantize(Decimal("0.01"))
        line_total = (unit_price * qty).quantize(Decimal("0.01"))
        subtotal += line_total
        line_items.append(
            {
                "dish_id": dish.id,
                "dish_name": dish.name,
                "quantity": qty,
                "unit_price": float(unit_price),
                "line_total": float(line_total),
                "is_available": bool(dish.is_available),
                "is_veg": bool(dish.is_veg),
                "image_url": dish.image_url,
                "spice_level": dish.spice_level,
            }
        )

    tax_rate = Decimal(str(rest.tax_rate or Decimal("0.00")))
    tax_amount = (subtotal * tax_rate).quantize(Decimal("0.01"))
    packaging_fee = Decimal(str(rest.packaging_fee or Decimal("0.00"))).quantize(Decimal("0.01")) if subtotal > 0 else Decimal("0.00")
    total_amount = (subtotal + tax_amount + packaging_fee).quantize(Decimal("0.01"))

    return {
        "tool": "calculate_cart_total",
        "restaurant_id": rest.id,
        "currency_symbol": rest.currency_symbol or "₹",
        "people": max(1, int(people or 1)),
        "items": line_items,
        "subtotal": float(subtotal),
        "tax_rate": float(tax_rate),
        "tax_amount": float(tax_amount),
        "packaging_fee": float(packaging_fee),
        "total_amount": float(total_amount),
        "unavailable_items": unavailable_items,
    }


def get_cart_tool(
    db: Session,
    snap: dict[str, Any],
    session: SmartDiningSession,
) -> dict[str, Any]:
    """Tool 9: Retrieve the authenticated session's persistent cart with live database totals."""
    raw_items = list(session.cart_items or [])
    totals = calculate_cart_total_tool(db, snap, raw_items)
    return {
        "tool": "get_cart",
        "session_id": session.id,
        **totals,
    }


def add_to_cart_tool(
    db: Session,
    snap: dict[str, Any],
    session: SmartDiningSession,
    items: list[dict[str, Any]],
    confirmed: bool = False,
    idempotency_key: str | None = None,
    replace_existing: bool = False,
) -> dict[str, Any]:
    """Tool 8: Add confirmed dishes to the session cart with idempotency and live availability/price validation."""
    if not confirmed:
        return {
            "tool": "add_to_cart",
            "added": False,
            "requires_confirmation": True,
            "message": "Explicit customer confirmation is required before modifying your cart.",
            **get_cart_tool(db, snap, session),
        }

    prefs = dict(session.preferences or {})
    seen_keys = list(prefs.get("_cart_idempotency_keys") or [])
    if idempotency_key and idempotency_key in seen_keys:
        cart_state = get_cart_tool(db, snap, session)
        return {
            "tool": "add_to_cart",
            "added": True,
            "idempotent_replay": True,
            "message": "These confirmed items were already added to your cart.",
            **cart_state,
        }

    dish_map: dict[str, Dish] = snap["dish_map"]
    for entry in items:
        did = str(entry.get("dish_id") or entry.get("id") or "").strip()
        dish = dish_map.get(did)
        if not dish:
            return {"tool": "add_to_cart", "added": False, "error": f"Dish '{did}' was not found on this restaurant's menu."}
        if not dish.is_available:
            return {"tool": "add_to_cart", "added": False, "error": f"'{dish.name}' is currently unavailable and cannot be added."}

    existing_map: dict[str, int] = {}
    if not replace_existing:
        for cur in list(session.cart_items or []):
            cid = str(cur.get("dish_id") or "").strip()
            if cid and cid in dish_map:
                existing_map[cid] = existing_map.get(cid, 0) + max(1, int(cur.get("quantity") or 1))

    for entry in items:
        did = str(entry.get("dish_id") or entry.get("id") or "").strip()
        qty = max(1, int(entry.get("quantity") or 1))
        if did in dish_map:
            existing_map[did] = existing_map.get(did, 0) + qty

    new_cart = [{"dish_id": did, "quantity": q} for did, q in existing_map.items()]
    session.cart_items = new_cart
    session.pending_confirmation = False
    if idempotency_key:
        seen_keys.append(idempotency_key)
        prefs["_cart_idempotency_keys"] = seen_keys[-25:]
        session.preferences = prefs
    db.commit()
    db.refresh(session)

    cart_state = get_cart_tool(db, snap, session)
    return {
        "tool": "add_to_cart",
        "added": True,
        "idempotent_replay": False,
        "message": "Confirmed dishes added to your cart.",
        **cart_state,
    }


def update_cart_tool(
    db: Session,
    snap: dict[str, Any],
    session: SmartDiningSession,
    action: str,
    dish_id: str | None = None,
    quantity: int = 1,
    replacement_dish_id: str | None = None,
    confirmed: bool = True,
) -> dict[str, Any]:
    """Tool 10: Modify existing session cart items (increment, decrement, set_qty, remove, replace, clear)."""
    if not confirmed:
        return {
            "tool": "update_cart",
            "updated": False,
            "requires_confirmation": True,
            **get_cart_tool(db, snap, session),
        }

    dish_map: dict[str, Dish] = snap["dish_map"]
    cart_map: dict[str, int] = {}
    for cur in list(session.cart_items or []):
        cid = str(cur.get("dish_id") or "").strip()
        if cid:
            cart_map[cid] = max(1, int(cur.get("quantity") or 1))

    act = (action or "").strip().lower()
    if act == "clear":
        cart_map.clear()
    elif act == "remove" and dish_id:
        cart_map.pop(dish_id, None)
    elif act == "increment" and dish_id and dish_id in dish_map and dish_map[dish_id].is_available:
        cart_map[dish_id] = cart_map.get(dish_id, 0) + max(1, quantity)
    elif act == "decrement" and dish_id and dish_id in cart_map:
        new_q = cart_map[dish_id] - max(1, quantity)
        if new_q <= 0:
            cart_map.pop(dish_id, None)
        else:
            cart_map[dish_id] = new_q
    elif act == "set_qty" and dish_id and dish_id in dish_map:
        if quantity <= 0:
            cart_map.pop(dish_id, None)
        elif dish_map[dish_id].is_available:
            cart_map[dish_id] = quantity
    elif act == "replace" and dish_id and replacement_dish_id and replacement_dish_id in dish_map:
        rep_dish = dish_map[replacement_dish_id]
        if not rep_dish.is_available:
            return {"tool": "update_cart", "updated": False, "error": f"'{rep_dish.name}' is currently unavailable."}
        old_qty = cart_map.pop(dish_id, max(1, quantity))
        cart_map[replacement_dish_id] = cart_map.get(replacement_dish_id, 0) + old_qty

    session.cart_items = [{"dish_id": did, "quantity": q} for did, q in cart_map.items()]
    db.commit()
    db.refresh(session)
    return {
        "tool": "update_cart",
        "updated": True,
        **get_cart_tool(db, snap, session),
    }


def get_order_status_tool(
    db: Session,
    snap: dict[str, Any],
    session: SmartDiningSession,
    order_id: str | None = None,
) -> dict[str, Any]:
    """Tool 11: Retrieve order status strictly scoped to this restaurant and session's confirmed orders."""
    rest: Restaurant = snap["rest"]
    allowed_ids = set(str(x) for x in (session.confirmed_order_ids or []))
    target_id = (order_id or "").strip()

    if target_id:
        if allowed_ids and target_id not in allowed_ids:
            return {
                "tool": "get_order_status",
                "found": False,
                "orders": [],
                "message": "That order ID is not linked to your current dining session.",
            }
        order = (
            db.query(Order)
            .filter(Order.id == target_id, Order.restaurant_id == rest.id)
            .first()
        )
        orders = [order] if order else []
    elif allowed_ids:
        orders = (
            db.query(Order)
            .filter(Order.restaurant_id == rest.id, Order.id.in_(list(allowed_ids)))
            .order_by(Order.created_at.desc())
            .all()
        )
    else:
        orders = []

    return {
        "tool": "get_order_status",
        "found": bool(orders),
        "orders": [
            {
                "order_id": o.id,
                "order_status": o.status,
                "payment_status": o.payment_status,
                "total_amount": float(o.total_amount),
                "table_number": o.table_number,
                "created_at": o.created_at.isoformat() if o.created_at else None,
            }
            for o in orders
        ],
    }
