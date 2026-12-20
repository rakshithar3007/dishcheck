from __future__ import annotations

import hashlib
import json
import logging
import re
import threading
import time
from pathlib import Path
from typing import Any

import chromadb
from fastembed import TextEmbedding
from sqlalchemy.orm import Session

from backend.config import settings
from backend.models import Category, Dish, DishEvidence, DishReview, Restaurant

logger = logging.getLogger("dishcheck.rag")

CHROMA_DIR: Path = Path(settings.CHROMA_PERSIST_DIR) if getattr(settings, "CHROMA_PERSIST_DIR", "") else (settings.BASE_DIR / "data" / "chroma")
if not CHROMA_DIR.is_absolute():
    CHROMA_DIR = (settings.BASE_DIR / CHROMA_DIR).resolve()

COLLECTION_NAME = "dishcheck_chunks"
MODEL_NAME = getattr(settings, "EMBEDDING_MODEL", "BAAI/bge-small-en-v1.5") or "BAAI/bge-small-en-v1.5"
MAX_VECTOR_DISTANCE = 0.62
SNAPSHOT_TTL_SECONDS = 60.0
INSUFFICIENT_MSG = (
    "Not enough information available in this restaurant's menu or approved review data "
    "to answer that confidently."
)
OFF_TOPIC_MSG = (
    "I can only help with questions about this restaurant's menu, ingredients, "
    "allergens, spice levels, prices, preparation style, and verified guest reviews."
)

_embedder: TextEmbedding | None = None
_chroma_client: chromadb.PersistentClient | None = None
_collection_cache: chromadb.Collection | None = None
_synced_hashes: dict[str, str] = {}
_snapshot_cache: dict[str, dict[str, Any]] = {}
_last_rag_error: str | None = None


def get_last_rag_error() -> str | None:
    """Return the most recent RAG initialization, sync, or retrieval error."""
    return _last_rag_error


_STOP_WORDS = {
    "a", "an", "and", "are", "about", "any", "available", "can", "could",
    "customer", "customers", "dish", "dishes", "do", "does", "for", "from",
    "good", "have", "here", "how", "i", "in", "is", "it", "many", "me", "menu",
    "much", "of", "on", "or", "price", "rate", "rating", "ratings",
    "recommend", "review", "reviews", "say", "saying", "tell", "that", "the",
    "this", "to", "trying", "what", "which", "with", "worth", "you", "your",
}

_FOOD_DOMAIN_HINTS = {
    "dish", "dishes", "menu", "food", "eat", "veg", "vegetarian", "non-veg",
    "spicy", "spice", "mild", "hot", "allergen", "allergy", "dairy", "nut",
    "nuts", "cashew", "almond", "pistachio", "gluten", "milk", "ghee",
    "shellfish", "ingredient", "ingredients", "price", "cost", "rupees",
    "review", "reviews", "rating", "ratings", "signature", "special",
    "preparation", "prep", "cooked", "nutrition", "nutritional", "calorie",
    "calories", "biryani", "paneer", "chicken", "lamb", "goat", "prawn",
    "naan", "paratha", "lassi", "phirni", "dal", "starter", "starters", "dessert", "desserts",
    "drink", "drinks", "non-vegetarian", "non-veg", "mutton", "fish", "egg", "seafood",
    "noodles", "rice", "curry", "bread", "breads", "cake", "cakes", "brownie", "pastry",
    "unavailable", "pizza", "dosa", "idli", "vada", "pongal", "coffee", "tea", "chai", "restaurant", "chef", "portion", "taste", "flavour", "mixed",
}

_chroma_lock = threading.RLock()
_embed_lock = threading.RLock()


def get_embedder() -> tuple[TextEmbedding, float]:
    global _embedder
    t0 = time.perf_counter()
    if _embedder is None:
        _embedder = TextEmbedding(model_name=MODEL_NAME)
    return _embedder, (time.perf_counter() - t0) * 1000.0


def reset_chroma_client() -> None:
    global _chroma_client, _collection_cache
    _chroma_client = None
    _collection_cache = None
    _synced_hashes.clear()


def get_collection() -> tuple[chromadb.Collection, float, float]:
    global _chroma_client, _collection_cache
    with _chroma_lock:
        CHROMA_DIR.mkdir(parents=True, exist_ok=True)
        t0 = time.perf_counter()
        if _chroma_client is None:
            _chroma_client = chromadb.PersistentClient(path=str(CHROMA_DIR))
        t1 = time.perf_counter()
        if _collection_cache is None:
            _collection_cache = _chroma_client.get_or_create_collection(
                name=COLLECTION_NAME,
                metadata={"hnsw:space": "cosine", "embedding_model": MODEL_NAME},
            )
        t2 = time.perf_counter()
        return _collection_cache, (t1 - t0) * 1000.0, (t2 - t1) * 1000.0


def _clean_meta(raw: dict[str, Any]) -> dict[str, str | int | float | bool]:
    out: dict[str, str | int | float | bool] = {}
    for k, v in raw.items():
        if v is None:
            continue
        if isinstance(v, list):
            out[k] = ", ".join(str(x) for x in v)
        elif isinstance(v, (str, int, float, bool)):
            out[k] = v
        else:
            out[k] = str(v)
    return out


def _load_restaurant_snapshot(
    db: Session,
    target_id: str,
    force: bool = False,
) -> dict[str, Any] | None:
    """Load restaurant, categories, dishes, and approved reviews once with TTL caching."""
    now = time.monotonic()
    cached = _snapshot_cache.get(target_id)
    if not force and cached and (now - cached["fetched_at"]) < SNAPSHOT_TTL_SECONDS:
        return cached

    rest = (
        db.query(Restaurant)
        .filter((Restaurant.id == target_id) | (Restaurant.slug == target_id))
        .first()
    )
    if not rest:
        return None

    cats = (
        db.query(Category)
        .filter(
            Category.restaurant_id == rest.id,
            Category.is_active.is_(True),
            Category.is_archived.is_(False),
        )
        .all()
    )
    cat_map = {c.id: c.name for c in cats}
    dishes = (
        db.query(Dish)
        .filter(
            Dish.restaurant_id == rest.id,
            Dish.is_archived.is_(False),
            Dish.category_id.in_(list(cat_map.keys()) or ["__none__"]),
        )
        .order_by(Dish.sort_order.asc())
        .all()
    )
    dish_map = {d.id: d for d in dishes}
    reviews = (
        db.query(DishReview)
        .filter(
            DishReview.restaurant_id == rest.id,
            DishReview.moderation_status == "approved",
        )
        .order_by(DishReview.created_at.desc())
        .all()
    )
    reviews_by_dish: dict[str, list[DishReview]] = {}
    for rev in reviews:
        reviews_by_dish.setdefault(rev.dish_id, []).append(rev)

    # Detach/snapshot ORM attributes cleanly so session close doesn't invalidate cached reads
    db.expunge_all()

    snapshot = {
        "rest": rest,
        "cat_map": cat_map,
        "dishes": dishes,
        "dish_map": dish_map,
        "reviews": reviews,
        "reviews_by_dish": reviews_by_dish,
        "fetched_at": now,
    }
    _snapshot_cache[rest.id] = snapshot
    if rest.slug:
        _snapshot_cache[rest.slug] = snapshot
    return snapshot


def sync_live_restaurant_chunks(
    db: Session,
    restaurant_id: str,
    force: bool = False,
    snapshot: dict[str, Any] | None = None,
) -> int:
    """Sync live DB restaurant, active menu dishes, and approved reviews into ChromaDB."""
    snap = snapshot or _load_restaurant_snapshot(db, restaurant_id, force=force)
    if not snap:
        return 0

    rest: Restaurant = snap["rest"]
    cat_map: dict[str, str] = snap["cat_map"]
    dishes: list[Dish] = snap["dishes"]
    dish_map: dict[str, Dish] = snap["dish_map"]
    reviews: list[DishReview] = snap["reviews"]

    records: list[dict[str, Any]] = []
    records.append(
        {
            "id": f"live_rest_{rest.id}",
            "text": (
                f"Restaurant: {rest.name} | Cuisine: {rest.cuisine_type} | "
                f"Location: {rest.neighborhood}, {rest.city} ({rest.address}) | "
                f"Hours: {rest.hours_detail or rest.hours_summary} | "
                f"Tagline: {rest.tagline}. Story: {rest.story} Atmosphere: {rest.atmosphere}"
            ),
            "meta": _clean_meta(
                {
                    "chunk_type": "restaurant_profile",
                    "restaurant_id": rest.id,
                    "restaurant_name": rest.name,
                    "data_origin": "live_db",
                }
            ),
        }
    )

    for d in dishes:
        cat_name = cat_map.get(d.category_id, "Menu")
        veg_label = "Vegetarian" if d.is_veg else "Non-Vegetarian"
        avail_label = "Available" if d.is_available else "Currently Sold Out"
        ing_str = ", ".join(d.ingredients or []) or "Not specified"
        all_str = ", ".join(d.allergens or []) or "No major allergens listed"
        diet_str = ", ".join(d.dietary_suitability or []) or veg_label
        records.append(
            {
                "id": f"live_menu_{rest.id}_{d.id}",
                "text": (
                    f"Restaurant: {rest.name} | Dish: {d.name} | Category: {cat_name} | "
                    f"Diet: {veg_label} | Price: {rest.currency_symbol}{float(d.price):.0f} | "
                    f"Status: {avail_label} | Spice Level: {d.spice_level} | "
                    f"Preparation: {d.prep_method} ({d.prep_time}) | "
                    f"Dietary Suitability: {diet_str}. "
                    f"Description: {d.detailed_desc or d.short_desc} "
                    f"Ingredients: {ing_str}. Allergens: {all_str}."
                ),
                "meta": _clean_meta(
                    {
                        "chunk_type": "menu_dish",
                        "document_type": "menu_dish",
                        "restaurant_id": rest.id,
                        "restaurant_name": rest.name,
                        "dish_id": d.id,
                        "dish_name": d.name,
                        "category": cat_name,
                        "food_type": (
                            "dessert"
                            if "dessert" in cat_name.lower()
                            else ("vegetarian" if d.is_veg else "non_vegetarian")
                        ),
                        "is_veg": bool(d.is_veg),
                        "dietary_classification": getattr(d, "dietary_classification", None) or ("vegetarian" if d.is_veg else "non_vegetarian"),
                        "availability": bool(d.is_available),
                        "spice_level": d.spice_level,
                        "price": float(d.price),
                        "price_inr": float(d.price),
                        "allergens": all_str,
                        "ingredients": ing_str,
                        "dietary_tags": diet_str,
                        "data_origin": "live_db",
                    }
                ),
            }
        )

    # Index structured 11-category DishEvidence documents from PostgreSQL
    ev_rows = db.query(DishEvidence).filter(DishEvidence.restaurant_id == rest.id).all()
    for ev in ev_rows:
        records.append(
            {
                "id": ev.id,
                "text": f"{rest.name} — {ev.dish_name} [{ev.evidence_category}] ({ev.verification_status}): {ev.content}",
                "meta": _clean_meta(
                    {
                        "chunk_type": "dish_evidence",
                        "document_type": "dish_evidence",
                        "evidence_category": ev.evidence_category,
                        "verification_status": ev.verification_status,
                        "source_type": ev.source_type,
                        "restaurant_id": rest.id,
                        "restaurant_name": rest.name,
                        "dish_id": ev.dish_id,
                        "dish_name": ev.dish_name,
                        "data_origin": "live_db",
                    }
                ),
            }
        )

    for rev in reviews:
        dish = dish_map.get(rev.dish_id)
        if not dish:
            continue
        rating_txt = f"{rev.overall_rating}/5" if rev.overall_rating is not None else "Not rated"
        comment_txt = (rev.comment or "").strip() or "Rated without written comment."
        dims = []
        if rev.taste_rating is not None:
            dims.append(f"Taste {rev.taste_rating}/5")
        if rev.portion_rating is not None:
            dims.append(f"Portion {rev.portion_rating}/5")
        if rev.value_rating is not None:
            dims.append(f"Value {rev.value_rating}/5")
        dims_str = f" ({', '.join(dims)})" if dims else ""
        sentiment = (
            "positive"
            if (rev.overall_rating is not None and rev.overall_rating >= 4)
            else ("mixed" if rev.overall_rating == 3 else ("negative" if rev.overall_rating is not None else "neutral"))
        )
        records.append(
            {
                "id": f"live_rev_{rev.id}",
                "text": (
                    f"{rest.name} — {dish.name} | Approved Guest Review by {rev.customer_name} | "
                    f"Rating: {rating_txt}{dims_str} | Sentiment: {sentiment} | "
                    f"Feedback: {comment_txt}"
                ),
                "meta": _clean_meta(
                    {
                        "chunk_type": "dish_evidence",
                        "restaurant_id": rest.id,
                        "restaurant_name": rest.name,
                        "dish_id": dish.id,
                        "dish_name": dish.name,
                        "review_id": rev.id,
                        "review_rating": rev.overall_rating,
                        "sentiment": sentiment,
                        "data_origin": "live_db",
                    }
                ),
            }
        )

    deduped_records: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    for rec in records:
        rid = str(rec["id"])
        if rid not in seen_ids:
            seen_ids.add(rid)
            deduped_records.append(rec)
    records = deduped_records

    digest = hashlib.sha256(
        json.dumps([(r["id"], r["text"]) for r in records], sort_keys=True).encode("utf-8")
    ).hexdigest()

    if not force and _synced_hashes.get(rest.id) == digest:
        return 0

    collection, _, _ = get_collection()
    try:
        with _chroma_lock:
            existing = collection.get(where={"$and": [{"restaurant_id": rest.id}, {"data_origin": "live_db"}]})
            existing_ids = set(existing.get("ids") or [])
            new_ids = {r["id"] for r in records}
            stale_ids = list(existing_ids - new_ids)
            if stale_ids:
                collection.delete(ids=stale_ids)
    except Exception as exc:
        logger.warning("Chroma cleanup failed, recreating collection %s: %s", COLLECTION_NAME, exc)
        reset_chroma_client()
        collection, _, _ = get_collection()
        try:
            with _chroma_lock:
                _chroma_client.delete_collection(COLLECTION_NAME)
        except Exception:
            pass
        _collection_cache = None
        collection, _, _ = get_collection()

    if records:
        vecs = _embed_texts([r["text"] for r in records])
        with _chroma_lock:
            collection.upsert(
                ids=[r["id"] for r in records],
                documents=[r["text"] for r in records],
                embeddings=vecs,
                metadatas=[r["meta"] for r in records],
            )

    _synced_hashes[rest.id] = digest
    return len(records)


def invalidate_rag_cache(restaurant_id: str | None = None) -> None:
    if restaurant_id:
        _synced_hashes.pop(restaurant_id, None)
        _snapshot_cache.pop(restaurant_id, None)
    else:
        _synced_hashes.clear()
        _snapshot_cache.clear()


def _tokenize(text: str) -> set[str]:
    return {t for t in re.findall(r"[a-z0-9]+", text.lower()) if t not in _STOP_WORDS and len(t) > 1}


def _match_dish_in_question(question: str, dishes: list[Dish]) -> Dish | None:
    q_lower = question.lower()
    q_tokens = _tokenize(question)
    if not q_tokens:
        return None

    best_dish: Dish | None = None
    best_score = 0.0

    for d in dishes:
        d_lower = d.name.lower()
        if d_lower in q_lower:
            return d
        alt_names = (getattr(d, "knowledge_meta", None) or {}).get("alternative_names") or []
        for alt in alt_names:
            if alt and alt.lower() in q_lower:
                return d
        d_tokens = _tokenize(d.name)
        if not d_tokens:
            continue
        overlap = q_tokens & d_tokens
        if not overlap:
            continue
        coverage = len(overlap) / len(d_tokens)
        score = len(overlap) * 2.0 + coverage
        if len(overlap) >= 2 or (len(d_tokens) == 1 and len(overlap) == 1):
            if score > best_score:
                best_score = score
                best_dish = d

    return best_dish


def _is_foreign_dish_query(
    db: Session,
    collection: chromadb.Collection,
    q_vec: list[float],
    resolved_id: str,
    question: str,
    local_dishes: list[Dish],
) -> bool:
    """Detect foreign-restaurant dish queries via fast ChromaDB lookup (no extra remote SQL)."""
    if _match_dish_in_question(question, local_dishes) is not None:
        return False
    q_tokens = _tokenize(question)
    if not q_tokens:
        return False
    foreign_hits = _query_collection_hits(
        db,
        resolved_id,
        collection,
        q_vec,
        {"restaurant_id": {"$ne": resolved_id}},
        n_results=3,
        question_text=question,
    )
    for h in foreign_hits:
        d_tokens = _tokenize(str(h["metadata"].get("dish_name", "")))
        if d_tokens and len(q_tokens & d_tokens) >= min(2, len(d_tokens)):
            return True
    return False


def _normalize_dish_query_text(text: str) -> str:
    s = (text or "").lower().replace("&", " and ")
    s = re.sub(r"[^a-z0-9\s]", " ", s)
    s = re.sub(r"\bkabab\b", "kebab", s)
    s = re.sub(r"\bbiriyani\b", "biryani", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def _match_multiple_dishes_in_question(question: str, dishes: list[Dish]) -> list[Dish]:
    """Return all distinct menu dishes explicitly named in question (ordered by appearance)."""
    q_norm = _normalize_dish_query_text(question)
    if not q_norm:
        return []
    found: list[tuple[int, int, Dish]] = []
    for d in dishes:
        d_norm = _normalize_dish_query_text(d.name)
        if not d_norm:
            continue
        pos = q_norm.find(d_norm)
        if pos != -1:
            found.append((pos, -len(d_norm), d))
    found.sort(key=lambda x: (x[0], x[1]))
    seen: set[str] = set()
    result: list[Dish] = []
    for _, _, d in found:
        if d.id not in seen:
            seen.add(d.id)
            result.append(d)
    return result


def _extract_comparison_terms(question: str) -> list[str]:
    """Extract two dish terms from explicit comparison queries like 'compare ...: A and B' or 'A vs B'."""
    q = (question or "").strip().rstrip(".?!")
    m = re.search(r":\s*(.+?)\s+(?:and|vs\.?|versus)\s+(.+)$", q, flags=re.IGNORECASE)
    if not m:
        m = re.search(r"\bcompare\b.*?\b(?:between|of)\b\s+(.+?)\s+(?:and|vs\.?|versus)\s+(.+)$", q, flags=re.IGNORECASE)
    if not m:
        m = re.search(r"\bcompare\b\s+(.+?)\s+(?:and|vs\.?|versus)\s+(.+)$", q, flags=re.IGNORECASE)
    if not m:
        return []
    return [m.group(1).strip(), m.group(2).strip()]


def _resolve_comparison_term(term: str, dishes: list[Dish]) -> list[Dish]:
    """Resolve a single comparison term to 0, 1, or multiple matching dishes."""
    t_norm = _normalize_dish_query_text(term)
    if not t_norm:
        return []
    exact = [d for d in dishes if _normalize_dish_query_text(d.name) == t_norm]
    if exact:
        return exact
    t_tokens = [tok.rstrip("s") if len(tok) > 3 else tok for tok in t_norm.split()]
    matches: list[Dish] = []
    for d in dishes:
        d_norm = _normalize_dish_query_text(d.name)
        d_tokens = [tok.rstrip("s") if len(tok) > 3 else tok for tok in d_norm.split()]
        if all(any(tt == dt for dt in d_tokens) for tt in t_tokens):
            matches.append(d)
    return matches


def _is_off_topic(question: str, local_dishes: list[Dish]) -> bool:
    if _match_dish_in_question(question, local_dishes) is not None:
        return False
    if _detect_intent(question) == "nutrition":
        return False
    words = set(re.findall(r"[a-z0-9-]+", question.lower()))
    if words & _FOOD_DOMAIN_HINTS:
        return False
    return len(words) >= 3


def _detect_intent(question: str) -> str:
    q = question.lower()
    if any(k in q for k in ("nutrition", "nutritional", "calorie", "calories", "protein", "carbs", "macro", "fat content", "sugar", "salt", "sodium", "low salt", "low sugar", "high protein")):
        return "nutrition"
    if any(k in q for k in ("portion", "serving size", "how big", "for two")):
        return "portion"
    if any(k in q for k in ("taste like", "flavour", "flavor", "texture", "less sweet", "sweetness")):
        return "taste_flavour"
    if any(k in q for k in ("unavailable", "sold out", "out of stock", "not available")):
        return "unavailable"
    if re.search(r"(?:below|under|less than|cheaper than|within|max)\s*(?:₹|rs\.?|inr)?\s*\d+", q):
        return "price_filter"
    if any(k in q for k in ("non-veg", "non vegetarian", "non-vegetarian", "meat", "chicken", "lamb", "goat", "mutton", "prawn", "seafood", "fish", "egg")):
        return "non_vegetarian"
    if any(k in q for k in ("vegetarian", "veg ", "veg?", "veggie", "vegan", "plant-based")):
        return "vegetarian"
    if any(k in q for k in ("dessert", "desserts", "sweet", "sweets", "cake", "cakes", "ice cream", "brownie", "brownies", "pastry", "pastries", "gulab jamun", "phirni")):
        return "desserts"
    if any(k in q for k in ("allergen", "allergy", "dairy", "tree nut", "tree nuts", "nut", "nuts", "cashew", "almond", "pistachio", "gluten", "milk", "ghee", "shellfish", "mustard")):
        return "allergen"
    if any(k in q for k in ("mixed review", "mixed reviews", "negative review", "complaints", "disliked")):
        return "mixed_reviews"
    if any(k in q for k in ("highest", "top rated", "best rated", "most popular", "highest customer rating", "highest ratings")):
        return "top_rated"
    if any(k in q for k in ("signature", "famous", "specialty", "speciality", "must try")):
        return "signature"
    if any(k in q for k in ("preparation", "prep style", "prepared", "cooked", "cooking style", "how is it made")):
        return "preparation"
    if any(k in q for k in ("spice-sensitive", "spice sensitive", "avoiding spicy", "not spicy", "mildest", "mild", "less spicy", "low spice", "spice", "spicy", "heat")):
        return "spice"
    if any(k in q for k in ("price", "cost", "how much", "rupees", "inr", "₹")):
        return "price"
    if any(k in q for k in ("ingredient", "made of", "inside", "contain")):
        return "ingredients"
    if any(k in q for k in ("review", "say", "feedback", "opinion", "worth", "like", "dislike", "positive", "negative", "taste", "portion")):
        return "reviews"
    return "general"


def _build_dish_feedback(reviews: list[DishReview]) -> dict[str, Any]:
    if not reviews:
        return {
            "average_rating": None,
            "review_count": 0,
            "has_text_reviews": False,
            "status_message": "No verified customer reviews are available for this dish yet.",
            "liked": [],
            "disliked": [],
            "excerpts": [],
        }

    ratings = [r.overall_rating for r in reviews if r.overall_rating is not None]
    avg_rating = round(sum(ratings) / len(ratings), 1) if ratings else None
    text_reviews = [r for r in reviews if (r.comment or "").strip()]

    liked: list[str] = []
    disliked: list[str] = []
    excerpts: list[dict[str, Any]] = []

    for r in text_reviews:
        comment = (r.comment or "").strip()
        excerpts.append(
            {
                "text": comment,
                "rating": r.overall_rating,
                "customer_name": r.customer_name or "Verified Guest",
            }
        )
        lower_c = comment.lower()
        caveat_match = re.search(r"\b(?:though|but|however|wish(?:ed)?)\b[, ]+(.*)", comment, flags=re.IGNORECASE)
        if caveat_match:
            caveat = caveat_match.group(1).strip().rstrip(".")
            if caveat:
                disliked.append(caveat[0].upper() + caveat[1:] + ".")
            lead = comment[: caveat_match.start()].strip(" ,.;—-")
            if lead and (r.overall_rating is None or r.overall_rating >= 4):
                liked.append(lead.rstrip(".") + ".")
        elif r.overall_rating is not None and r.overall_rating <= 3:
            disliked.append(comment)
        elif any(neg in lower_c for neg in ("too spicy", "small", "dry", "salty", "cold", "late")):
            disliked.append(comment)
        else:
            liked.append(comment)

    status_msg = None
    if not text_reviews:
        status_msg = "Ratings are available, but written customer review text is unavailable."

    return {
        "average_rating": avg_rating,
        "review_count": len(reviews),
        "has_text_reviews": bool(text_reviews),
        "status_message": status_msg,
        "liked": liked[:3],
        "disliked": disliked[:3],
        "excerpts": excerpts[:4],
    }


def _dish_to_structured_card(
    dish: Dish,
    cat_name: str,
    currency_symbol: str,
    reviews: list[DishReview],
    include_feedback: bool = True,
) -> dict[str, Any]:
    dc = getattr(dish, "dietary_classification", None) or ("vegetarian" if dish.is_veg else "non_vegetarian")
    diet_label = "Eggetarian" if dc == "eggetarian" else ("Vegetarian" if dish.is_veg else "Non-Vegetarian")
    return {
        "id": dish.id,
        "name": dish.name,
        "image_url": dish.image_url or "",
        "price_text": f"{currency_symbol}{float(dish.price):.0f}",
        "category": cat_name,
        "diet_label": diet_label,
        "dietary_classification": dc,
        "spice_level": dish.spice_level or "Medium",
        "available": bool(dish.is_available),
        "prep_method": dish.prep_method or "",
        "prep_time": dish.prep_time or "",
        "description": dish.short_desc or dish.detailed_desc or "",
        "ingredients": list(dish.ingredients or []),
        "allergens": list(dish.allergens or []),
        "nutrition": (dish.knowledge_meta or {}).get("nutrition_info"),
        "feedback": _build_dish_feedback(reviews) if include_feedback else None,
    }


def _query_collection_hits(
    db: Session,
    resolved_id: str,
    collection: chromadb.Collection | None,
    q_vec: list[float] | None,
    where_clause: dict[str, Any],
    n_results: int,
    question_text: str = "",
) -> list[dict[str, Any]]:
    if collection is None:
        return []

    def _run(col: chromadb.Collection) -> list[dict[str, Any]]:
        if _use_onnx_embedder() and q_vec is not None:
            with _chroma_lock:
                res = col.query(
                    query_embeddings=[q_vec],
                    n_results=max(1, n_results),
                    where=where_clause,
                    include=["documents", "metadatas", "distances"],
                )
            out: list[dict[str, Any]] = []
            for i, cid in enumerate(res.get("ids", [[]])[0]):
                doc_txt = res["documents"][0][i]
                dist = float(res["distances"][0][i])
                q_toks = _tokenize(question_text)
                kw_bonus = 0.0
                if q_toks:
                    d_toks = _tokenize(doc_txt)
                    kw_bonus = 0.08 * (len(q_toks & d_toks) / max(1, len(q_toks)))
                out.append(
                    {
                        "chunk_id": cid,
                        "distance": round(max(0.0, dist - kw_bonus), 4),
                        "metadata": res["metadatas"][0][i],
                        "document": doc_txt,
                    }
                )
            out.sort(key=lambda x: x["distance"])
            return out

        # Memory-safe ChromaDB metadata retrieval + lexical distance ranking (512 MB Render tier)
        with _chroma_lock:
            got = col.get(where=where_clause, include=["documents", "metadatas"])
        q_toks = _tokenize(question_text)
        scored: list[dict[str, Any]] = []
        for i, cid in enumerate(got.get("ids") or []):
            doc = (got.get("documents") or [])[i] or ""
            meta = (got.get("metadatas") or [])[i] or {}
            d_toks = _tokenize(doc + " " + str(meta.get("dish_name", "")))
            overlap = len(q_toks & d_toks) if q_toks else 0
            dist = round(max(0.05, 0.55 - min(overlap, 5) * 0.08), 4)
            scored.append({"chunk_id": cid, "distance": dist, "metadata": meta, "document": doc})
        scored.sort(key=lambda x: x["distance"])
        return scored[: max(1, n_results)]

    try:
        return _run(collection)
    except Exception as exc:
        logger.warning("Chroma query error (%s); resetting client and re-syncing %s", exc, resolved_id)
        try:
            reset_chroma_client()
            sync_live_restaurant_chunks(db, resolved_id, force=True)
            col, _, _ = get_collection()
            return _run(col)
        except Exception as retry_exc:
            global _last_rag_error
            _last_rag_error = f"{type(retry_exc).__name__}: {retry_exc}"
            logger.exception("ChromaDB retry failed; falling back to verified DB snapshot: %s", retry_exc)
            return []


def _format_plain_answer(structured: dict[str, Any]) -> str:
    if structured["layout"] in ("insufficient", "off_topic"):
        return structured["summary"]

    lines: list[str] = [structured["heading"], structured["summary"]]
    for d in structured.get("dishes", []):
        lines.append(
            f"- {d['name']} ({d['price_text']}, {d['diet_label']}, Spice: {d['spice_level']}): {d['description']}"
        )
        if d.get("ingredients"):
            lines.append(f"  Ingredients: {', '.join(d['ingredients'])}")
        if d.get("prep_method"):
            lines.append(f"  Preparation: {d['prep_method']} ({d.get('prep_time', '')})".strip())
        if d.get("allergens"):
            lines.append(f"  Allergens: {', '.join(d['allergens'])}")
        fb = d.get("feedback")
        if fb:
            if fb["review_count"] == 0:
                lines.append(f"  Customer feedback: {fb['status_message']}")
            else:
                r_txt = f"{fb['average_rating']}/5" if fb["average_rating"] is not None else "Not rated"
                lines.append(f"  Customer feedback: {r_txt} from {fb['review_count']} verified review(s).")
                if fb["status_message"]:
                    lines.append(f"  Note: {fb['status_message']}")
                for ex in fb["excerpts"][:2]:
                    lines.append(f'  "{ex["text"]}"')
    return "\n".join(lines).strip()


def answer_question(
    db: Session,
    restaurant_id: str | None,
    restaurant_slug: str | None,
    restaurant_name: str | None,
    selected_dish: dict[str, Any] | None,
    question: str,
    top_k: int = 6,
    language: str | None = None,
    conversation_history: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Multilingual wrapper around _answer_question_core: detects language, translates query to English for ChromaDB/DB, and localizes answer."""
    from backend.services.i18n_service import detect_language, localize_response, translate_query_to_english

    target_lang = detect_language(question, preferred_language=language)
    en_question = translate_query_to_english(question, target_lang) if target_lang != "en" else question
    res = _answer_question_core(
        db=db,
        restaurant_id=restaurant_id,
        restaurant_slug=restaurant_slug,
        restaurant_name=restaurant_name,
        selected_dish=selected_dish,
        question=en_question or question,
        top_k=top_k,
        conversation_history=conversation_history,
    )
    if target_lang != "en":
        if res.get("answer"):
            res["answer"] = localize_response(res["answer"], target_lang)
        if isinstance(res.get("structured"), dict) and res["structured"].get("summary"):
            res["structured"]["summary"] = localize_response(res["structured"]["summary"], target_lang)
    res["language"] = target_lang
    return res


def _answer_question_core(
    db: Session,
    restaurant_id: str | None,
    restaurant_slug: str | None,
    restaurant_name: str | None,
    selected_dish: dict[str, Any] | None,
    question: str,
    top_k: int = 6,
    conversation_history: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Run metadata-filtered ChromaDB retrieval with TTL snapshot caching and stage timing logs."""
    t_start = time.perf_counter()
    timings: dict[str, float] = {
        "snapshot_load_ms": 0.0,
        "chroma_init_ms": 0.0,
        "collection_load_ms": 0.0,
        "db_sync_ms": 0.0,
        "embedding_gen_ms": 0.0,
        "restaurant_filter_ms": 0.0,
        "menu_query_ms": 0.0,
        "review_query_ms": 0.0,
        "context_build_ms": 0.0,
        "generation_ms": 0.0,
        "total_ms": 0.0,
    }

    target_id = restaurant_id or restaurant_slug or "mr-biriyaniwala"
    t0 = time.perf_counter()
    snap = _load_restaurant_snapshot(db, target_id)
    timings["snapshot_load_ms"] = round((time.perf_counter() - t0) * 1000.0, 2)

    if not snap:
        return {
            "answer": INSUFFICIENT_MSG,
            "sources": [],
            "matches": [],
            "structured": {"layout": "insufficient", "heading": "Unavailable", "summary": INSUFFICIENT_MSG, "dishes": []},
            "restaurant_id": target_id,
            "mode": "local_rag",
            "timings_ms": timings,
        }

    rest: Restaurant = snap["rest"]
    cat_map: dict[str, str] = snap["cat_map"]
    dishes: list[Dish] = snap["dishes"]
    dish_map: dict[str, Dish] = snap["dish_map"]
    reviews_by_dish: dict[str, list[DishReview]] = snap["reviews_by_dish"]
    resolved_id = rest.id
    resolved_name = rest.name or restaurant_name or "DishCheck Restaurant"

    t_sync = time.perf_counter()
    vector_ready = True
    try:
        sync_live_restaurant_chunks(db, resolved_id, snapshot=snap)
    except Exception as exc:
        global _last_rag_error
        _last_rag_error = f"sync:{type(exc).__name__}: {exc}"
        logger.exception("ChromaDB sync failed; continuing with verified DB snapshot: %s", exc)
        vector_ready = False
    timings["db_sync_ms"] = round((time.perf_counter() - t_sync) * 1000.0, 2)

    if _is_off_topic(question, dishes):
        timings["total_ms"] = round((time.perf_counter() - t_start) * 1000.0, 2)
        logger.info("RAG off-topic query=%r timings=%s", question, timings)
        return {
            "answer": OFF_TOPIC_MSG,
            "sources": [],
            "matches": [],
            "structured": {"layout": "off_topic", "heading": "Menu & Dining Assistant", "summary": OFF_TOPIC_MSG, "dishes": []},
            "restaurant_id": resolved_id,
            "mode": "local_rag",
            "timings_ms": timings,
        }

    collection = None
    q_vec: list[float] | None = None
    if vector_ready:
        try:
            collection, c_init_ms, c_load_ms = get_collection()
            timings["chroma_init_ms"] = round(c_init_ms, 2)
            timings["collection_load_ms"] = round(c_load_ms, 2)

            t_emb = time.perf_counter()
            q_vec = _embed_texts([question])[0]
            timings["embedding_gen_ms"] = round((time.perf_counter() - t_emb) * 1000.0, 2)
        except Exception as exc:
            _last_rag_error = f"embed:{type(exc).__name__}: {exc}"
            logger.exception("Chroma/FastEmbed init failed; continuing with verified DB snapshot: %s", exc)
            vector_ready = False
            collection = None
            q_vec = None

    t_rf = time.perf_counter()
    is_foreign = (
        _is_foreign_dish_query(db, collection, q_vec, resolved_id, question, dishes)
        if (vector_ready and collection is not None and q_vec is not None)
        else False
    )
    timings["restaurant_filter_ms"] = round((time.perf_counter() - t_rf) * 1000.0, 2)
    if is_foreign:
        timings["total_ms"] = round((time.perf_counter() - t_start) * 1000.0, 2)
        logger.info("RAG foreign-dish blocked query=%r timings=%s", question, timings)
        return {
            "answer": INSUFFICIENT_MSG,
            "sources": [],
            "matches": [],
            "structured": {"layout": "insufficient", "heading": "Not on this menu", "summary": INSUFFICIENT_MSG, "dishes": []},
            "restaurant_id": resolved_id,
            "mode": "local_rag",
            "timings_ms": timings,
        }

    t_ctx = time.perf_counter()
    intent = _detect_intent(question)
    last_assistant_msg = ""
    if conversation_history:
        for msg in reversed(conversation_history):
            if isinstance(msg, dict) and msg.get("role") == "assistant":
                last_assistant_msg = str(msg.get("content") or "")
                break
    is_pending_cmp_clarification = (
        "matches multiple dishes" in last_assistant_msg
        or "did not match any dish" in last_assistant_msg
    )
    if is_pending_cmp_clarification:
        intent = "nutrition"
    explicit_dish = _match_dish_in_question(question, dishes)
    if explicit_dish is None and selected_dish and selected_dish.get("id") in dish_map:
        explicit_dish = dish_map[selected_dish["id"]]
    if explicit_dish is None and conversation_history and re.search(r"\b(it|its|this dish|that dish)\b", question.lower()):
        for msg in reversed(conversation_history):
            if isinstance(msg, dict) and msg.get("content"):
                hist_match = _match_dish_in_question(str(msg["content"]), dishes)
                if hist_match is not None:
                    explicit_dish = hist_match
                    break

    verified_dishes: list[Dish] = []
    supporting_hits: list[dict[str, Any]] = []
    seen_ids: set[str] = set()

    def _add_hit(h: dict[str, Any]) -> None:
        if h["chunk_id"] not in seen_ids:
            seen_ids.add(h["chunk_id"])
            supporting_hits.append(h)

    if intent == "nutrition":
        q_low = question.lower()
        sim_caveat = " (Simulated demo data from generic standard recipes; not restaurant-verified or for medical/dietary decisions.)"
        matched_multi = _match_multiple_dishes_in_question(question, dishes)
        comp_terms = _extract_comparison_terms(question) if len(matched_multi) < 2 else []
        if len(matched_multi) < 2 and not comp_terms and is_pending_cmp_clarification:
            parts = [p.strip() for p in re.split(r"\s+(?:and|vs\.?|versus)\s+|,", question.strip().rstrip(".?!"), flags=re.IGNORECASE) if p.strip()]
            if len(parts) == 2:
                comp_terms = parts
            elif len(parts) == 1:
                m_prev = re.search(r'"[^"]+"\s+matched\s+([^.]+)\.', last_assistant_msg)
                if m_prev:
                    comp_terms = [m_prev.group(1).strip(), parts[0]]
        if len(matched_multi) < 2 and len(comp_terms) == 2:
            pending_candidates: list[Dish] = []
            if is_pending_cmp_clarification:
                cand_names: list[str] = []
                cand_names.extend(re.findall(r'"[^"]+"\s+matched\s+([^.]+)\.', last_assistant_msg))
                for opts_str in re.findall(r"matches multiple dishes \(([^)]+)\)", last_assistant_msg):
                    cand_names.extend(o.strip() for o in opts_str.split(",") if o.strip())
                norm_cands = {_normalize_dish_query_text(n) for n in cand_names}
                pending_candidates = [d for d in dishes if _normalize_dish_query_text(d.name) in norm_cands]

            def _resolve_with_pending(t: str) -> list[Dish]:
                if pending_candidates:
                    sub = _resolve_comparison_term(t, pending_candidates)
                    if sub:
                        return sub
                return _resolve_comparison_term(t, dishes)

            res_a = _resolve_with_pending(comp_terms[0])
            res_b = _resolve_with_pending(comp_terms[1])
            if len(res_a) == 1 and len(res_b) == 1 and res_a[0].id != res_b[0].id:
                matched_multi = [res_a[0], res_b[0]]
            else:
                notes: list[str] = []
                cand_dishes: list[Dish] = []
                for term, res_list in ((comp_terms[0], res_a), (comp_terms[1], res_b)):
                    if len(res_list) == 1:
                        notes.append(f'"{term}" matched {res_list[0].name}.')
                        cand_dishes.append(res_list[0])
                    elif len(res_list) > 1:
                        opts = ", ".join(d.name for d in res_list[:5])
                        notes.append(f'"{term}" matches multiple dishes ({opts}) — please specify which one you mean.')
                        cand_dishes.extend(res_list[:5])
                    else:
                        notes.append(f'"{term}" did not match any dish on this menu — please provide a valid menu dish.')
                ans = " ".join(notes)
                timings["total_ms"] = round((time.perf_counter() - t_start) * 1000.0, 2)
                return {
                    "answer": ans,
                    "sources": [],
                    "matches": [{"dish_id": d.id, "dish_name": d.name} for d in cand_dishes],
                    "structured": {
                        "layout": "insufficient" if not cand_dishes else "multi_dish",
                        "heading": "Please Clarify Dishes to Compare",
                        "summary": ans,
                        "dishes": [
                            _dish_to_structured_card(d, cat_map.get(d.category_id, "Menu"), rest.currency_symbol, reviews_by_dish.get(d.id, []), include_feedback=False)
                            for d in cand_dishes
                        ],
                    },
                    "restaurant_id": resolved_id,
                    "mode": "local_rag",
                    "timings_ms": timings,
                }

        if len(matched_multi) >= 2:
            comp_dishes = matched_multi[:4]
            fresh_meta = {
                did: km
                for did, km in db.query(Dish.id, Dish.knowledge_meta)
                .filter(Dish.id.in_([d.id for d in comp_dishes]))
                .all()
            }
            lines: list[str] = []
            has_sim = False
            cal_pairs: list[tuple[str, float]] = []
            prot_pairs: list[tuple[str, float]] = []
            for d in comp_dishes:
                km = fresh_meta.get(d.id, d.knowledge_meta) or {}
                nut = km.get("nutrition_info")
                if not nut:
                    lines.append(f"{d.name}: nutritional information is not available.")
                    continue
                if nut.get("data_status") == "simulated_demo":
                    has_sim = True
                lv = nut.get("levels") or {}
                cal = nut.get("calories_kcal")
                prot = nut.get("protein_g")
                if cal is not None:
                    cal_pairs.append((d.name, float(cal)))
                if prot is not None:
                    prot_pairs.append((d.name, float(prot)))
                cal_txt = f"{cal} kcal ({lv.get('calories')})" if cal is not None else "N/A"
                prot_txt = f"{prot} g ({lv.get('protein')})" if prot is not None else "N/A"
                srv_txt = f" [{nut['serving_size']}]" if nut.get("serving_size") else ""
                lines.append(f"{d.name}{srv_txt}: Calories {cal_txt}, Protein {prot_txt}")

            cmp_notes: list[str] = []
            if len(cal_pairs) >= 2:
                top_cal = max(cal_pairs, key=lambda x: x[1])
                cmp_notes.append(f"Higher calories: {top_cal[0]} ({top_cal[1]} kcal)")
            if len(prot_pairs) >= 2:
                top_prot = max(prot_pairs, key=lambda x: x[1])
                cmp_notes.append(f"Higher protein: {top_prot[0]} ({top_prot[1]} g)")

            ans = " | ".join(lines)
            if cmp_notes:
                ans += ". " + "; ".join(cmp_notes) + "."
            if has_sim:
                ans += sim_caveat

            timings["total_ms"] = round((time.perf_counter() - t_start) * 1000.0, 2)
            return {
                "answer": ans,
                "sources": [],
                "matches": [{"dish_id": d.id, "dish_name": d.name} for d in comp_dishes],
                "structured": {
                    "layout": "multi_dish",
                    "heading": f"Nutrition Comparison · {rest.name}",
                    "summary": ans,
                    "dishes": [
                        _dish_to_structured_card(d, cat_map.get(d.category_id, "Menu"), rest.currency_symbol, reviews_by_dish.get(d.id, []), include_feedback=False)
                        for d in comp_dishes
                    ],
                },
                "restaurant_id": resolved_id,
                "mode": "local_rag",
                "timings_ms": timings,
            }

        is_menu_wide_rank = bool(
            re.search(
                r"\b(which dish|highest|lowest|most|least|in the menu|on the menu|across the menu|show dishes|show me dishes)\b",
                q_low,
            )
        )
        if explicit_dish is not None and not is_menu_wide_rank:
            nut = (explicit_dish.knowledge_meta or {}).get("nutrition_info")
            if not nut:
                timings["total_ms"] = round((time.perf_counter() - t_start) * 1000.0, 2)
                return {
                    "answer": INSUFFICIENT_MSG,
                    "sources": [],
                    "matches": [],
                    "structured": {
                        "layout": "insufficient",
                        "heading": "Nutritional Information Unavailable",
                        "summary": INSUFFICIENT_MSG,
                        "dishes": [],
                    },
                    "restaurant_id": resolved_id,
                    "mode": "local_rag",
                    "timings_ms": timings,
                }
            levels = nut.get("levels") or {}
            parts = []
            if nut.get("calories_kcal") is not None:
                parts.append(f"Calories: {nut['calories_kcal']} kcal ({levels.get('calories')})")
            if nut.get("protein_g") is not None:
                parts.append(f"Protein: {nut['protein_g']} g ({levels.get('protein')})")
            if nut.get("sugar_g") is not None:
                parts.append(f"Sugar: {nut['sugar_g']} g ({levels.get('sugar')})")
            if nut.get("salt_g") is not None:
                parts.append(f"Salt (equivalent): {nut['salt_g']} g ({levels.get('salt')})")
            serving_txt = f" per serving ({nut['serving_size']})" if nut.get("serving_size") else " per serving"
            caveat = sim_caveat if nut.get("data_status") == "simulated_demo" else ""
            ans = f"Nutritional details for {explicit_dish.name}{serving_txt}: {', '.join(parts)}.{caveat}"
            card = _dish_to_structured_card(
                explicit_dish, cat_map.get(explicit_dish.category_id, "Menu"),
                rest.currency_symbol, reviews_by_dish.get(explicit_dish.id, []), include_feedback=False,
            )
            timings["total_ms"] = round((time.perf_counter() - t_start) * 1000.0, 2)
            return {
                "answer": ans,
                "sources": [],
                "matches": [{"dish_id": explicit_dish.id, "dish_name": explicit_dish.name}],
                "structured": {
                    "layout": "single_dish",
                    "heading": explicit_dish.name,
                    "summary": ans,
                    "dishes": [card],
                },
                "restaurant_id": resolved_id,
                "mode": "local_rag",
                "timings_ms": timings,
            }

        # Menu-wide nutrition comparison / filter
        if "protein" in q_low:
            metric_key, metric_label, unit, reverse = "protein_g", "protein", "g", True
        elif "sugar" in q_low:
            metric_key, metric_label, unit, reverse = "sugar_g", "sugar", "g", False
        elif "salt" in q_low or "sodium" in q_low:
            metric_key, metric_label, unit, reverse = "salt_g", "salt (equivalent)", "g", False
        else:
            metric_key, metric_label, unit, reverse = "calories_kcal", "calories", "kcal", False

        candidates = [
            d for d in dishes
            if ((d.knowledge_meta or {}).get("nutrition_info") or {}).get(metric_key) is not None
        ]
        if not candidates:
            timings["total_ms"] = round((time.perf_counter() - t_start) * 1000.0, 2)
            return {
                "answer": INSUFFICIENT_MSG,
                "sources": [],
                "matches": [],
                "structured": {
                    "layout": "insufficient",
                    "heading": "Nutritional Information Unavailable",
                    "summary": INSUFFICIENT_MSG,
                    "dishes": [],
                },
                "restaurant_id": resolved_id,
                "mode": "local_rag",
                "timings_ms": timings,
            }
        candidates.sort(
            key=lambda d: float(((d.knowledge_meta or {}).get("nutrition_info") or {}).get(metric_key, 0.0)),
            reverse=reverse,
        )
        top_dishes = candidates[:4]
        has_sim = any(((d.knowledge_meta or {}).get("nutrition_info") or {}).get("data_status") == "simulated_demo" for d in top_dishes)
        summary_items = [
            f"{d.name} ({((d.knowledge_meta or {}).get('nutrition_info') or {}).get(metric_key)} {unit})"
            for d in top_dishes
        ]
        ans = f"Dishes by {metric_label}: {', '.join(summary_items)}." + (sim_caveat if has_sim else "")
        timings["total_ms"] = round((time.perf_counter() - t_start) * 1000.0, 2)
        return {
            "answer": ans,
            "sources": [],
            "matches": [{"dish_id": d.id, "dish_name": d.name} for d in top_dishes],
            "structured": {
                "layout": "multi_dish",
                "heading": f"Nutrition Comparison · {rest.name}",
                "summary": ans,
                "dishes": [
                    _dish_to_structured_card(d, cat_map.get(d.category_id, "Menu"), rest.currency_symbol, reviews_by_dish.get(d.id, []), include_feedback=False)
                    for d in top_dishes
                ],
            },
            "restaurant_id": resolved_id,
            "mode": "local_rag",
            "timings_ms": timings,
        }

    # Case A: Single-dish intent
    if explicit_dish is not None:
        verified_dishes = [explicit_dish]
        tq = time.perf_counter()
        for h in _query_collection_hits(
            db, resolved_id, collection, q_vec,
            {"$and": [{"restaurant_id": resolved_id}, {"dish_id": explicit_dish.id}]},
            n_results=6,
        ):
            _add_hit(h)
        timings["menu_query_ms"] = round((time.perf_counter() - tq) * 1000.0, 2)

        d_reviews = reviews_by_dish.get(explicit_dish.id, [])
        card = _dish_to_structured_card(
            explicit_dish, cat_map.get(explicit_dish.category_id, "Menu"),
            rest.currency_symbol, d_reviews, include_feedback=True,
        )
        if intent == "price":
            summary = f"{explicit_dish.name} is priced at {card['price_text']} ({card['diet_label']}, {card['spice_level']} spice)."
        elif intent == "allergen":
            allergens_txt = ", ".join(card["allergens"]) or "No verified allergen list recorded; please confirm with the kitchen."
            summary = f"Allergen details for {explicit_dish.name}: {allergens_txt}."
        elif intent == "preparation":
            prep_txt = f"{explicit_dish.prep_method} ({explicit_dish.prep_time})".strip()
            summary = f"{explicit_dish.name} preparation style: {prep_txt}." if prep_txt else INSUFFICIENT_MSG
        elif intent == "spice":
            sl = (explicit_dish.spice_level or "").lower()
            suit = (
                "suitable for spice-sensitive guests"
                if sl in ("mild", "mild-medium")
                else ("moderately spiced" if sl == "medium" else "not recommended if avoiding spicy food")
            )
            summary = f"{explicit_dish.name} has a {card['spice_level']} spice level and is {suit}."
        elif intent == "ingredients":
            ing_txt = ", ".join(card["ingredients"]) or "Not specified"
            summary = f"{explicit_dish.name} is prepared with: {ing_txt}."
        elif intent == "portion":
            km = getattr(explicit_dish, "knowledge_meta", None) or {}
            ps = km.get("portion_size") or "Standard single restaurant serving"
            summary = f"Portion size for {explicit_dish.name}: {ps}."
        elif intent == "taste_flavour":
            km = getattr(explicit_dish, "knowledge_meta", None) or {}
            tp = km.get("taste_profile") or "Balanced savoury & aromatic"
            tx = km.get("texture") or "Freshly cooked"
            summary = f"{explicit_dish.name} taste & texture: {tp} ({tx})."
        elif intent == "vegetarian":
            dc = getattr(explicit_dish, "dietary_classification", None) or ("vegetarian" if explicit_dish.is_veg else "non_vegetarian")
            if "vegan" in question.lower():
                summary = (
                    f"{explicit_dish.name} is classified as {dc}; dairy/ghee/animal-derived ingredients may be present unless explicitly marked vegan."
                )
            else:
                summary = (
                    f"Yes, {explicit_dish.name} is vegetarian."
                    if dc in ("vegetarian", "vegan")
                    else f"No, {explicit_dish.name} is {dc.replace('_', '-')}."
                )
        else:
            summary = explicit_dish.short_desc or f"Verified menu and review details for {explicit_dish.name}."

        structured = {"layout": "single_dish", "heading": explicit_dish.name, "summary": summary, "dishes": [card]}

    # Case B: Mixed reviews / general customer review lookup across dishes
    elif intent == "mixed_reviews":
        mixed_dishes = []
        for d in dishes:
            revs = reviews_by_dish.get(d.id, [])
            fb = _build_dish_feedback(revs)
            if fb["disliked"] or any(r.overall_rating is not None and r.overall_rating <= 3 for r in revs):
                mixed_dishes.append(d)
        verified_dishes = mixed_dishes
        if verified_dishes:
            tr = time.perf_counter()
            for h in _query_collection_hits(
                db, resolved_id, collection, q_vec,
                {"$and": [{"restaurant_id": resolved_id}, {"chunk_type": "dish_evidence"}]},
                n_results=8,
            ):
                if h["metadata"].get("dish_id") in {d.id for d in verified_dishes}:
                    _add_hit(h)
            timings["review_query_ms"] = round((time.perf_counter() - tr) * 1000.0, 2)
            structured = {
                "layout": "multi_dish",
                "heading": f"Dishes with Mixed Guest Feedback · {resolved_name}",
                "summary": f"Dishes at {resolved_name} where verified guest reviews mention caveats or mixed ratings:",
                "dishes": [
                    _dish_to_structured_card(d, cat_map.get(d.category_id, "Menu"), rest.currency_symbol, reviews_by_dish.get(d.id, []), include_feedback=True)
                    for d in verified_dishes
                ],
            }
        else:
            structured = {"layout": "insufficient", "heading": "Mixed Reviews", "summary": INSUFFICIENT_MSG, "dishes": []}

    # Case C: Ingredients across matching category/name (e.g. "What are the ingredients in the biryani dishes?")
    elif intent == "ingredients":
        q_tokens = _tokenize(question)
        matched = [
            d for d in dishes
            if any(tok in d.name.lower() or tok in cat_map.get(d.category_id, "").lower() for tok in q_tokens)
        ]
        verified_dishes = matched or dishes[:4]
        tq = time.perf_counter()
        for h in _query_collection_hits(
            db, resolved_id, collection, q_vec,
            {"$and": [{"restaurant_id": resolved_id}, {"chunk_type": "menu_dish"}]},
            n_results=max(top_k, len(dishes)),
        ):
            if h["metadata"].get("dish_id") in {d.id for d in verified_dishes}:
                _add_hit(h)
        timings["menu_query_ms"] = round((time.perf_counter() - tq) * 1000.0, 2)
        structured = {
            "layout": "multi_dish",
            "heading": f"Dish Ingredients · {resolved_name}",
            "summary": f"Verified ingredients from the {resolved_name} menu:",
            "dishes": [
                _dish_to_structured_card(d, cat_map.get(d.category_id, "Menu"), rest.currency_symbol, reviews_by_dish.get(d.id, []), include_feedback=False)
                for d in verified_dishes
            ],
        }

    # Case D: Allergen scan across the active menu
    elif intent == "allergen":
        q_lower = question.lower()
        terms: list[str] = []
        if any(k in q_lower for k in ("dairy", "milk", "paneer", "ghee", "butter", "yoghurt", "cream")):
            terms.extend(["dairy", "milk", "paneer", "ghee", "butter", "yoghurt", "cream"])
        if any(k in q_lower for k in ("nut", "nuts", "cashew", "almond", "pistachio")):
            terms.extend(["nut", "cashew", "almond", "pistachio"])
        if "gluten" in q_lower or "wheat" in q_lower:
            terms.extend(["gluten", "wheat", "flour", "naan", "paratha"])
        if "shellfish" in q_lower or "prawn" in q_lower:
            terms.extend(["shellfish", "prawn"])
        if "mustard" in q_lower:
            terms.append("mustard")

        for d in dishes:
            blob = " ".join(list(d.allergens or []) + list(d.ingredients or [])).lower()
            if terms and any(t in blob for t in terms):
                verified_dishes.append(d)

        if verified_dishes:
            tq = time.perf_counter()
            for h in _query_collection_hits(
                db, resolved_id, collection, q_vec,
                {"$and": [{"restaurant_id": resolved_id}, {"chunk_type": "menu_dish"}]},
                n_results=max(top_k, len(dishes)),
            ):
                if h["metadata"].get("dish_id") in {d.id for d in verified_dishes}:
                    _add_hit(h)
            timings["menu_query_ms"] = round((time.perf_counter() - tq) * 1000.0, 2)
            structured = {
                "layout": "multi_dish",
                "heading": f"Allergen Check · {resolved_name}",
                "summary": (
                    f"Dishes at {resolved_name} with confirmed allergen/ingredient matches "
                    "(please confirm severe allergies with the kitchen for cross-contact):"
                ),
                "dishes": [
                    _dish_to_structured_card(d, cat_map.get(d.category_id, "Menu"), rest.currency_symbol, reviews_by_dish.get(d.id, []), include_feedback=False)
                    for d in verified_dishes
                ],
            }
        else:
            structured = {"layout": "insufficient", "heading": "Allergen Check", "summary": INSUFFICIENT_MSG, "dishes": []}

    # Case E: Signature dishes
    elif intent == "signature":
        verified_dishes = [d for d in dishes if d.is_featured] or dishes[:3]
        if verified_dishes:
            tq = time.perf_counter()
            for h in _query_collection_hits(
                db, resolved_id, collection, q_vec,
                {"restaurant_id": resolved_id},
                n_results=max(top_k, 8),
            ):
                if h["metadata"].get("dish_id") in {d.id for d in verified_dishes}:
                    _add_hit(h)
            timings["menu_query_ms"] = round((time.perf_counter() - tq) * 1000.0, 2)
            structured = {
                "layout": "multi_dish",
                "heading": f"Signature Dishes · {resolved_name}",
                "summary": f"Featured signature dishes at {resolved_name} ({rest.tagline}):",
                "dishes": [
                    _dish_to_structured_card(d, cat_map.get(d.category_id, "Menu"), rest.currency_symbol, reviews_by_dish.get(d.id, []), include_feedback=True)
                    for d in verified_dishes
                ],
            }
        else:
            structured = {"layout": "insufficient", "heading": "Signature Dishes", "summary": INSUFFICIENT_MSG, "dishes": []}

    # Case F: Highest customer ratings OR general customer reviews across dishes
    elif intent in ("top_rated", "reviews"):
        scored: list[tuple[float, int, Dish]] = []
        for d in dishes:
            revs = reviews_by_dish.get(d.id, [])
            nums = [r.overall_rating for r in revs if r.overall_rating is not None]
            if nums:
                scored.append((sum(nums) / len(nums), len(revs), d))
        scored.sort(key=lambda x: (x[0], x[1]), reverse=True)
        verified_dishes = [item[2] for item in scored[:5]]
        if verified_dishes:
            tr = time.perf_counter()
            for h in _query_collection_hits(
                db, resolved_id, collection, q_vec,
                {"$and": [{"restaurant_id": resolved_id}, {"chunk_type": "dish_evidence"}]},
                n_results=8,
            ):
                if h["metadata"].get("dish_id") in {d.id for d in verified_dishes}:
                    _add_hit(h)
            timings["review_query_ms"] = round((time.perf_counter() - tr) * 1000.0, 2)
            structured = {
                "layout": "multi_dish",
                "heading": f"Guest Reviews · {resolved_name}",
                "summary": f"Verified guest ratings and review highlights at {resolved_name}:",
                "dishes": [
                    _dish_to_structured_card(d, cat_map.get(d.category_id, "Menu"), rest.currency_symbol, reviews_by_dish.get(d.id, []), include_feedback=True)
                    for d in verified_dishes
                ],
            }
        else:
            structured = {"layout": "insufficient", "heading": "Guest Reviews", "summary": INSUFFICIENT_MSG, "dishes": []}

    # Case U: Unavailable / sold-out dishes
    elif intent == "unavailable":
        verified_dishes = [d for d in dishes if not d.is_available]
        if verified_dishes:
            allowed_ids = {d.id for d in verified_dishes}
            tq = time.perf_counter()
            for h in _query_collection_hits(
                db, resolved_id, collection, q_vec,
                {"$and": [{"restaurant_id": resolved_id}, {"chunk_type": "menu_dish"}, {"availability": False}]},
                n_results=max(top_k, len(verified_dishes)),
            ):
                if h["metadata"].get("dish_id") in allowed_ids:
                    _add_hit(h)
            timings["menu_query_ms"] = round((time.perf_counter() - tq) * 1000.0, 2)
            structured = {
                "layout": "multi_dish",
                "heading": f"Currently Unavailable · {resolved_name}",
                "summary": f"{len(verified_dishes)} dish(es) at {resolved_name} are currently marked unavailable / sold out:",
                "dishes": [
                    _dish_to_structured_card(d, cat_map.get(d.category_id, "Menu"), rest.currency_symbol, reviews_by_dish.get(d.id, []), include_feedback=False)
                    for d in verified_dishes
                ],
            }
        else:
            structured = {
                "layout": "multi_dish",
                "heading": f"Menu Availability · {resolved_name}",
                "summary": f"All active dishes at {resolved_name} are currently available.",
                "dishes": [],
            }

    # Case P: Price ceiling filter (e.g. "Show dishes below ₹250.")
    elif intent == "price_filter":
        q_lower = question.lower()
        m = re.search(r"(?:below|under|less than|cheaper than|within|max)\s*(?:₹|rs\.?|inr)?\s*(\d+)", q_lower)
        max_price = float(m.group(1)) if m else 250.0
        candidates = [d for d in dishes if float(d.price) <= max_price]
        if any(k in q_lower for k in ("non-veg", "non vegetarian", "non-vegetarian")):
            candidates = [d for d in candidates if not d.is_veg]
        elif any(k in q_lower for k in ("vegetarian", "veg ", "veg?")):
            candidates = [d for d in candidates if d.is_veg]
        if any(k in q_lower for k in ("dessert", "desserts", "sweet")):
            candidates = [d for d in candidates if "dessert" in cat_map.get(d.category_id, "").lower()]
        verified_dishes = sorted(candidates, key=lambda d: float(d.price))
        if verified_dishes:
            allowed_ids = {d.id for d in verified_dishes}
            tq = time.perf_counter()
            for h in _query_collection_hits(
                db, resolved_id, collection, q_vec,
                {"$and": [{"restaurant_id": resolved_id}, {"chunk_type": "menu_dish"}]},
                n_results=max(top_k, len(dishes)),
            ):
                if h["metadata"].get("dish_id") in allowed_ids:
                    _add_hit(h)
            timings["menu_query_ms"] = round((time.perf_counter() - tq) * 1000.0, 2)
            structured = {
                "layout": "multi_dish",
                "heading": f"Dishes Under {rest.currency_symbol}{max_price:.0f} · {resolved_name}",
                "summary": f"Found {len(verified_dishes)} dishes at {resolved_name} priced at or below {rest.currency_symbol}{max_price:.0f}:",
                "dishes": [
                    _dish_to_structured_card(d, cat_map.get(d.category_id, "Menu"), rest.currency_symbol, reviews_by_dish.get(d.id, []), include_feedback=False)
                    for d in verified_dishes
                ],
            }
        else:
            structured = {"layout": "insufficient", "heading": "Price Filter", "summary": INSUFFICIENT_MSG, "dishes": []}

    # Case D2: Desserts & sweets
    elif intent == "desserts":
        q_lower = question.lower()
        verified_dishes = [d for d in dishes if "dessert" in cat_map.get(d.category_id, "").lower()]
        wants_popular = any(k in q_lower for k in ("popular", "best", "top", "rated", "recommend", "review"))
        if wants_popular:
            verified_dishes.sort(
                key=lambda d: (
                    sum(r.overall_rating for r in reviews_by_dish.get(d.id, []) if r.overall_rating is not None)
                    / max(1, len([r for r in reviews_by_dish.get(d.id, []) if r.overall_rating is not None])),
                    len(reviews_by_dish.get(d.id, [])),
                ),
                reverse=True,
            )
        if verified_dishes:
            allowed_ids = {d.id for d in verified_dishes}
            tq = time.perf_counter()
            for h in _query_collection_hits(
                db, resolved_id, collection, q_vec,
                {"$and": [{"restaurant_id": resolved_id}, {"chunk_type": "menu_dish"}]},
                n_results=max(top_k, len(dishes)),
            ):
                if h["metadata"].get("dish_id") in allowed_ids:
                    _add_hit(h)
            timings["menu_query_ms"] = round((time.perf_counter() - tq) * 1000.0, 2)
            structured = {
                "layout": "multi_dish",
                "heading": f"Desserts · {resolved_name}",
                "summary": f"Available desserts on the {resolved_name} menu ({len(verified_dishes)} items):",
                "dishes": [
                    _dish_to_structured_card(d, cat_map.get(d.category_id, "Menu"), rest.currency_symbol, reviews_by_dish.get(d.id, []), include_feedback=wants_popular)
                    for d in verified_dishes
                ],
            }
        else:
            structured = {"layout": "insufficient", "heading": "Desserts", "summary": INSUFFICIENT_MSG, "dishes": []}

    # Case G: Vegetarian menu listing
    elif intent == "vegetarian":
        q_lower = question.lower()
        verified_dishes = [d for d in dishes if d.is_veg]
        wants_reviews = any(k in q_lower for k in ("good review", "reviews", "rated", "popular", "best", "recommend"))
        if wants_reviews:
            rated_veg = [
                d for d in verified_dishes
                if any(r.overall_rating is not None and r.overall_rating >= 4 for r in reviews_by_dish.get(d.id, []))
            ]
            if rated_veg:
                rated_veg.sort(
                    key=lambda d: (
                        sum(r.overall_rating for r in reviews_by_dish.get(d.id, []) if r.overall_rating is not None)
                        / max(1, len([r for r in reviews_by_dish.get(d.id, []) if r.overall_rating is not None])),
                        len(reviews_by_dish.get(d.id, [])),
                    ),
                    reverse=True,
                )
                verified_dishes = rated_veg
        if verified_dishes:
            tq = time.perf_counter()
            for h in _query_collection_hits(
                db, resolved_id, collection, q_vec,
                {"$and": [{"restaurant_id": resolved_id}, {"chunk_type": "menu_dish"}, {"is_veg": True}]},
                n_results=max(top_k, len(verified_dishes)),
            ):
                if h["metadata"].get("is_veg") is True:
                    _add_hit(h)
            timings["menu_query_ms"] = round((time.perf_counter() - tq) * 1000.0, 2)
            structured = {
                "layout": "multi_dish",
                "heading": f"Vegetarian Options · {resolved_name}",
                "summary": f"Here are {len(verified_dishes)} vegetarian options from the {resolved_name} menu. All information is based on this restaurant's available menu.",
                "dishes": [
                    _dish_to_structured_card(d, cat_map.get(d.category_id, "Menu"), rest.currency_symbol, reviews_by_dish.get(d.id, []), include_feedback=wants_reviews)
                    for d in verified_dishes
                ],
            }
        else:
            structured = {"layout": "insufficient", "heading": "Vegetarian Options", "summary": INSUFFICIENT_MSG, "dishes": []}

    # Case H: Non-vegetarian menu listing
    elif intent == "non_vegetarian":
        q_lower = question.lower()
        verified_dishes = [d for d in dishes if not d.is_veg]
        meat_kw = next((w for w in ("chicken", "lamb", "goat", "mutton", "prawn", "fish", "egg", "seafood") if w in q_lower), None)
        if meat_kw:
            filtered = [
                d for d in verified_dishes
                if meat_kw in d.name.lower()
                or meat_kw in cat_map.get(d.category_id, "").lower()
                or meat_kw in " ".join(d.ingredients or []).lower()
            ]
            if filtered:
                verified_dishes = filtered
        if any(k in q_lower for k in ("starter", "starters", "kebab", "tikka", "appetizer")):
            starter_filtered = [
                d for d in verified_dishes
                if "starter" in cat_map.get(d.category_id, "").lower()
                or any(k in d.name.lower() for k in ("tikka", "kebab", "tandoori", "65", "lollipop", "chilli", "wings", "pepper"))
            ]
            if starter_filtered:
                verified_dishes = starter_filtered
        if verified_dishes:
            allowed_ids = {d.id for d in verified_dishes}
            tq = time.perf_counter()
            for h in _query_collection_hits(
                db, resolved_id, collection, q_vec,
                {"$and": [{"restaurant_id": resolved_id}, {"chunk_type": "menu_dish"}, {"is_veg": False}]},
                n_results=max(top_k, len(verified_dishes)),
            ):
                if h["metadata"].get("dish_id") in allowed_ids:
                    _add_hit(h)
            timings["menu_query_ms"] = round((time.perf_counter() - tq) * 1000.0, 2)
            structured = {
                "layout": "multi_dish",
                "heading": f"Non-Vegetarian Options · {resolved_name}",
                "summary": f"Verified non-vegetarian dishes on the {resolved_name} menu:",
                "dishes": [
                    _dish_to_structured_card(d, cat_map.get(d.category_id, "Menu"), rest.currency_symbol, reviews_by_dish.get(d.id, []), include_feedback=False)
                    for d in verified_dishes
                ],
            }
        else:
            structured = {"layout": "insufficient", "heading": "Non-Vegetarian Options", "summary": INSUFFICIENT_MSG, "dishes": []}

    # Case I: Spice-sensitive / mildest dishes
    elif intent == "spice":
        q_lower = question.lower()
        wants_veg = any(k in q_lower for k in ("vegetarian", "vegan")) or bool(re.search(r"(?<!non-)(?<!non )\bveg\b", q_lower))
        spice_pool = [d for d in dishes if d.is_veg] if wants_veg else dishes
        wants_mild = any(k in q_lower for k in ("sensitive", "avoid", "mildest", "mild", "not spicy", "less spicy", "low spice"))
        if wants_mild:
            verified_dishes = sorted(
                [d for d in spice_pool if (d.spice_level or "").lower() in ("mild", "mild-medium")],
                key=lambda d: 0 if (d.spice_level or "").lower() == "mild" else 1,
            )
            heading = f"Mildest & Spice-Sensitive Options · {resolved_name}"
            summary = f"Mildest {'vegetarian ' if wants_veg else ''}dishes at {resolved_name} (marked Mild or Mild-Medium on the verified menu):"
        else:
            verified_dishes = [d for d in spice_pool if (d.spice_level or "").lower() in ("medium-hot", "hot")]
            heading = f"Spicier Dishes · {resolved_name}"
            summary = f"{'Vegetarian d' if wants_veg else 'D'}ishes at {resolved_name} with Medium-Hot or Hot spice levels:"

        if verified_dishes:
            allowed_ids = {d.id for d in verified_dishes}
            tq = time.perf_counter()
            for h in _query_collection_hits(
                db, resolved_id, collection, q_vec,
                {"restaurant_id": resolved_id},
                n_results=max(8, top_k),
            ):
                if h["metadata"].get("dish_id") in allowed_ids:
                    _add_hit(h)
            timings["menu_query_ms"] = round((time.perf_counter() - tq) * 1000.0, 2)
            structured = {
                "layout": "multi_dish",
                "heading": heading,
                "summary": summary,
                "dishes": [
                    _dish_to_structured_card(d, cat_map.get(d.category_id, "Menu"), rest.currency_symbol, reviews_by_dish.get(d.id, []), include_feedback=True)
                    for d in verified_dishes
                ],
            }
        else:
            structured = {"layout": "insufficient", "heading": "Spice Guidance", "summary": INSUFFICIENT_MSG, "dishes": []}

    # Case J: Semantic search fallback
    else:
        tq = time.perf_counter()
        raw_hits = _query_collection_hits(
            db, resolved_id, collection, q_vec,
            {"restaurant_id": resolved_id},
            n_results=top_k,
            question_text=question,
        )
        timings["menu_query_ms"] = round((time.perf_counter() - tq) * 1000.0, 2)
        relevant_hits = [h for h in raw_hits if h["distance"] <= MAX_VECTOR_DISTANCE]
        for h in relevant_hits:
            did = h["metadata"].get("dish_id")
            if did and did in dish_map and dish_map[did] not in verified_dishes:
                verified_dishes.append(dish_map[did])
            _add_hit(h)

        if not verified_dishes:
            structured = {"layout": "insufficient", "heading": "No Verified Match", "summary": INSUFFICIENT_MSG, "dishes": []}
        else:
            verified_dishes = verified_dishes[:4]
            allowed_ids = {d.id for d in verified_dishes}
            supporting_hits = [h for h in supporting_hits if h["metadata"].get("dish_id") in allowed_ids]
            layout = "single_dish" if len(verified_dishes) == 1 else "multi_dish"
            structured = {
                "layout": layout,
                "heading": verified_dishes[0].name if layout == "single_dish" else f"Verified Matches · {resolved_name}",
                "summary": (
                    verified_dishes[0].short_desc
                    if layout == "single_dish"
                    else f"Here are the verified dishes at {resolved_name} matching your question:"
                ),
                "dishes": [
                    _dish_to_structured_card(
                        d, cat_map.get(d.category_id, "Menu"), rest.currency_symbol,
                        reviews_by_dish.get(d.id, []), include_feedback=(layout == "single_dish"),
                    )
                    for d in verified_dishes
                ],
            }

    timings["context_build_ms"] = round((time.perf_counter() - t_ctx) * 1000.0, 2)

    t_gen = time.perf_counter()
    sources: list[str] = []
    for d in verified_dishes:
        sources.append(f"{d.name} – Menu")
        if structured["layout"] not in ("insufficient", "off_topic"):
            fb = _build_dish_feedback(reviews_by_dish.get(d.id, []))
            if fb["review_count"] > 0 and (structured["layout"] == "single_dish" or intent in ("reviews", "mixed_reviews", "top_rated", "spice", "signature")):
                sources.append(f"{d.name} – Customer Reviews ({fb['review_count']})")

    verified_dish_ids = {d.id for d in verified_dishes}
    filtered_matches = [
        h for h in supporting_hits
        if h["metadata"].get("restaurant_id") == resolved_id
        and (not verified_dish_ids or h["metadata"].get("dish_id") in verified_dish_ids)
    ][:top_k]

    answer_text = _format_plain_answer(structured)
    timings["generation_ms"] = round((time.perf_counter() - t_gen) * 1000.0, 2)
    timings["total_ms"] = round((time.perf_counter() - t_start) * 1000.0, 2)
    logger.info(
        "RAG request | env=%s | restaurant=%s | collection=%s | intent=%s | query=%r | evidence_count=%d | mode=%s | timings_ms=%s",
        _detect_environment(),
        resolved_id,
        COLLECTION_NAME,
        intent,
        question,
        len(filtered_matches),
        "local_rag" if vector_ready else "verified_db_fallback",
        timings,
    )

    return {
        "answer": answer_text,
        "sources": list(dict.fromkeys(sources)),
        "matches": filtered_matches,
        "structured": structured,
        "restaurant_id": resolved_id,
        "mode": "local_rag" if vector_ready else "verified_db_fallback",
        "timings_ms": timings,
    }


def _detect_environment() -> str:
    import os
    if os.getenv("RENDER") or os.getenv("RENDER_EXTERNAL_URL") or os.getenv("RENDER_SERVICE_ID"):
        return "production"
    return "local"


def _use_onnx_embedder() -> bool:
    import os
    if _detect_environment() == "local":
        return True
    return os.getenv("ENABLE_FASTEMBED_IN_PROD", "").lower() == "true"


def _lightweight_hash_vec(text: str, dim: int = 384) -> list[float]:
    """Zero-dependency 384-dim normalized hash vector matching ChromaDB collection dimensions."""
    vec = [0.0] * dim
    tokens = re.findall(r"[a-z0-9]+", text.lower())
    for tok in tokens:
        h = int(hashlib.md5(tok.encode("utf-8")).hexdigest(), 16)
        idx = h % dim
        sign = 1.0 if ((h >> 8) & 1) == 0 else -1.0
        vec[idx] += sign
    norm = sum(x * x for x in vec) ** 0.5
    if norm > 0:
        vec = [x / norm for x in vec]
    return vec


def _embed_texts(texts: list[str]) -> list[list[float]]:
    if _use_onnx_embedder():
        with _embed_lock:
            embedder, _ = get_embedder()
            return [v.tolist() for v in embedder.embed(texts)]
    return [_lightweight_hash_vec(t) for t in texts]


def ensure_synthetic_chunks_if_empty(collection: chromadb.Collection, embedder: TextEmbedding) -> int:
    """Safely ingest processed/chunks.jsonl once if the ephemeral ChromaDB store is empty."""
    if collection.count() > 0:
        return 0
    chunks_path = settings.BASE_DIR / "data" / "processed" / "chunks.jsonl"
    if not chunks_path.exists():
        logger.warning("Dataset file %s not found; skipping base chunk ingestion.", chunks_path)
        return 0

    rows = []
    with chunks_path.open("r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            obj = json.loads(line)
            cid = obj.get("chunk_id") or obj.get("id")
            txt = obj.get("text") or obj.get("document") or ""
            meta = _clean_meta(obj.get("metadata") or {})
            if cid and txt:
                rows.append((cid, txt, meta))

    if not rows:
        return 0

    batch_size = 64
    for i in range(0, len(rows), batch_size):
        batch = rows[i : i + batch_size]
        vecs = [v.tolist() for v in embedder.embed([r[1] for r in batch])]
        collection.upsert(
            ids=[r[0] for r in batch],
            documents=[r[1] for r in batch],
            embeddings=vecs,
            metadatas=[r[2] for r in batch],
        )
    logger.info("Ingested %d base dataset chunks into %s from %s", len(rows), COLLECTION_NAME, chunks_path)
    return len(rows)


def warm_and_log_startup(db: Session) -> dict[str, Any]:
    """Initialize ChromaDB + FastEmbed with production diagnostics and repeatable dataset check."""
    env_name = _detect_environment()
    col_names: list[str] = []
    col_counts: dict[str, int] = {}
    embedder_ok = False
    chroma_ok = False

    try:
        col, init_ms, load_ms = get_collection()
        chroma_ok = True
        with _chroma_lock:
            for c in _chroma_client.list_collections():
                col_names.append(c.name)
                col_counts[c.name] = _chroma_client.get_collection(c.name).count()
        if _use_onnx_embedder():
            embedder, emb_ms = get_embedder()
            embedder_ok = True
            with _chroma_lock:
                c_cnt = col.count()
            if c_cnt == 0:
                ensure_synthetic_chunks_if_empty(col, embedder)
        else:
            emb_ms = 0.0
            embedder_ok = True
        sync_live_restaurant_chunks(db, "mr-biriyaniwala")
        with _chroma_lock:
            col_counts[COLLECTION_NAME] = col.count()
        logger.info(
            "Startup RAG ready | env=%s | chroma_dir=%s | exists=%s | collections=%s | embedder=%s (ok=%s, %.1fms)",
            env_name, CHROMA_DIR, CHROMA_DIR.exists(), col_counts, MODEL_NAME, embedder_ok, emb_ms,
        )
    except Exception as exc:
        global _last_rag_error
        _last_rag_error = f"startup:{type(exc).__name__}: {exc}"
        logger.exception("Startup RAG warm-up failed (env=%s, chroma_dir=%s): %s", env_name, CHROMA_DIR, exc)

    return {
        "environment": env_name,
        "chroma_dir": str(CHROMA_DIR),
        "chroma_dir_exists": CHROMA_DIR.exists(),
        "chroma_ok": chroma_ok,
        "collections": col_counts,
        "embedder_loaded": embedder_ok,
    }


def get_rag_health() -> dict[str, Any]:
    count = None
    col_ok = False
    col_counts: dict[str, int] = {}
    try:
        col, _, _ = get_collection()
        count = col.count()
        col_ok = True
        if _chroma_client:
            for c in _chroma_client.list_collections():
                col_counts[c.name] = _chroma_client.get_collection(c.name).count()
    except Exception as exc:
        col_ok = False
        err = f"{type(exc).__name__}: {exc}"
    else:
        err = _last_rag_error
    return {
        "environment": _detect_environment(),
        "chroma_dir": str(CHROMA_DIR),
        "chroma_dir_exists": CHROMA_DIR.exists(),
        "collection_name": COLLECTION_NAME,
        "collection_ok": col_ok,
        "document_count": count,
        "collections": col_counts,
        "embedding_model": MODEL_NAME,
        "embedder_loaded": _embedder is not None,
        "last_error": err,
    }
