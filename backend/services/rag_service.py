from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any

import chromadb
from fastembed import TextEmbedding
from sqlalchemy.orm import Session

from backend.config import settings
from backend.models import Category, Dish, DishReview, Restaurant

CHROMA_DIR: Path = settings.BASE_DIR / "data" / "chroma"
COLLECTION_NAME = "dishcheck_chunks"
MODEL_NAME = "BAAI/bge-small-en-v1.5"

_embedder: TextEmbedding | None = None
_chroma_client: chromadb.PersistentClient | None = None
_synced_hashes: dict[str, str] = {}


def get_embedder() -> TextEmbedding:
    global _embedder
    if _embedder is None:
        _embedder = TextEmbedding(model_name=MODEL_NAME)
    return _embedder


def get_collection() -> chromadb.Collection:
    global _chroma_client
    CHROMA_DIR.mkdir(parents=True, exist_ok=True)
    if _chroma_client is None:
        _chroma_client = chromadb.PersistentClient(path=str(CHROMA_DIR))
    return _chroma_client.get_or_create_collection(
        name=COLLECTION_NAME,
        metadata={"hnsw:space": "cosine", "embedding_model": MODEL_NAME},
    )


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


def sync_live_restaurant_chunks(db: Session, restaurant_id: str, force: bool = False) -> int:
    """Sync live DB restaurant, active menu dishes, and approved reviews into ChromaDB."""
    rest = (
        db.query(Restaurant)
        .filter((Restaurant.id == restaurant_id) | (Restaurant.slug == restaurant_id))
        .first()
    )
    if not rest:
        return 0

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

    records: list[dict[str, Any]] = []
    # 1. Restaurant profile chunk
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

    # 2. Menu dish chunks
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
                        "restaurant_id": rest.id,
                        "restaurant_name": rest.name,
                        "dish_id": d.id,
                        "dish_name": d.name,
                        "category": cat_name,
                        "is_veg": bool(d.is_veg),
                        "availability": bool(d.is_available),
                        "spice_level": d.spice_level,
                        "price_inr": float(d.price),
                        "allergens": all_str,
                        "ingredients": ing_str,
                        "dietary_tags": diet_str,
                        "data_origin": "live_db",
                    }
                ),
            }
        )

    # 3. Approved DishCheck review chunks (pending/rejected are never indexed)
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

    digest = hashlib.sha256(
        json.dumps([(r["id"], r["text"]) for r in records], sort_keys=True).encode("utf-8")
    ).hexdigest()

    collection = get_collection()
    if not force and _synced_hashes.get(rest.id) == digest:
        return 0

    # Remove previous live_db chunks for this restaurant so edits/deletions/unapprovals sync cleanly
    existing = collection.get(where={"$and": [{"restaurant_id": rest.id}, {"data_origin": "live_db"}]})
    if existing and existing.get("ids"):
        collection.delete(ids=existing["ids"])

    if records:
        embedder = get_embedder()
        vecs = [v.tolist() for v in embedder.embed([r["text"] for r in records])]
        collection.add(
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
    else:
        _synced_hashes.clear()


def _extract_field(doc: str, label: str) -> str:
    m = re.search(rf"{re.escape(label)}:\s*([^|.\n]+(?:\([^)]*\))?)", doc)
    return m.group(1).strip() if m else ""


def _synthesize_grounded_answer(
    question: str,
    restaurant_name: str,
    selected_dish_name: str | None,
    hits: list[dict[str, Any]],
) -> tuple[str, list[str]]:
    if not hits:
        return (
            f"I don't have menu or review records matching that question for {restaurant_name} yet.",
            [],
        )

    q_lower = question.lower()
    menu_hits = [h for h in hits if h["metadata"].get("chunk_type") == "menu_dish"]
    evidence_hits = [h for h in hits if h["metadata"].get("chunk_type") == "dish_evidence"]
    rest_hits = [h for h in hits if h["metadata"].get("chunk_type") == "restaurant_profile"]

    primary_dish = None
    if selected_dish_name:
        for h in menu_hits:
            if h["metadata"].get("dish_name", "").lower() == selected_dish_name.lower():
                primary_dish = h
                break
    if primary_dish is None and menu_hits:
        primary_dish = menu_hits[0]

    sources: list[str] = []
    parts: list[str] = []

    if any(k in q_lower for k in ("vegetarian", "veg ", "vegan", "plant")):
        veg_dishes = [
            h["metadata"].get("dish_name")
            for h in menu_hits
            if h["metadata"].get("is_veg") is True
            or (
                "vegetarian" in str(h["metadata"].get("dietary_tags", "")).lower()
                and "non-vegetarian" not in str(h["metadata"].get("dietary_tags", "")).lower()
            )
        ]
        if primary_dish and selected_dish_name:
            tags_lower = str(primary_dish["metadata"].get("dietary_tags", "")).lower()
            is_v = primary_dish["metadata"].get("is_veg") is True or (
                "vegetarian" in tags_lower and "non-vegetarian" not in tags_lower
            )
            diet_str = primary_dish["metadata"].get("dietary_tags") or ("Vegetarian" if is_v else "Non-Vegetarian")
            parts.append(
                f"{primary_dish['metadata'].get('dish_name')} is {'suitable for vegetarians' if is_v else 'not vegetarian'} ({diet_str})."
            )
        elif veg_dishes:
            unique_veg = list(dict.fromkeys(veg_dishes))[:6]
            parts.append(f"Vegetarian options at {restaurant_name} include: {', '.join(unique_veg)}.")

    elif any(k in q_lower for k in ("allergen", "nut", "cashew", "almond", "dairy", "gluten", "milk", "ghee", "shellfish", "prawn")):
        if primary_dish:
            dname = primary_dish["metadata"].get("dish_name")
            allergens = primary_dish["metadata"].get("allergens") or _extract_field(primary_dish["document"], "Allergens")
            ingredients = primary_dish["metadata"].get("ingredients") or _extract_field(primary_dish["document"], "Ingredients")
            parts.append(f"{dname} allergen info: {allergens}. Key ingredients: {ingredients}.")

    elif any(k in q_lower for k in ("spice", "spicy", "mild", "hot", "heat")):
        if primary_dish and selected_dish_name:
            dname = primary_dish["metadata"].get("dish_name")
            spice = primary_dish["metadata"].get("spice_level") or _extract_field(primary_dish["document"], "Spice Level")
            parts.append(f"{dname} has a {spice} spice level.")
        elif menu_hits:
            mild_list = [
                f"{h['metadata'].get('dish_name')} ({h['metadata'].get('spice_level')})"
                for h in menu_hits[:5]
                if h["metadata"].get("spice_level")
            ]
            if mild_list:
                parts.append(f"Spice levels from the menu: {', '.join(mild_list)}.")

    elif any(k in q_lower for k in ("ingredient", "made of", "inside", "contain")):
        if primary_dish:
            dname = primary_dish["metadata"].get("dish_name")
            ing = primary_dish["metadata"].get("ingredients") or _extract_field(primary_dish["document"], "Ingredients")
            parts.append(f"{dname} is prepared with: {ing}.")

    elif any(k in q_lower for k in ("portion", "size", "enough", "share", "price", "cost", "how much")):
        if primary_dish:
            dname = primary_dish["metadata"].get("dish_name")
            price = primary_dish["metadata"].get("price_inr")
            prep = _extract_field(primary_dish["document"], "Preparation")
            price_txt = f"₹{price:.0f}" if isinstance(price, (int, float)) else ""
            parts.append(f"{dname} ({price_txt}) — {prep or primary_dish['document']}.")

    if any(k in q_lower for k in ("review", "say", "feedback", "opinion", "good", "bad", "negative", "positive", "worth", "taste", "portion", "special")) or not parts:
        if not parts and primary_dish:
            parts.append(primary_dish["document"])
        if evidence_hits:
            snippets = []
            for eh in evidence_hits[:3]:
                txt = eh["document"].split("Feedback:")[-1].split("Evidence:")[-1].strip()
                sent = eh["metadata"].get("sentiment", "")
                snippets.append(f"[{sent}] {txt}" if sent else txt)
            parts.append("Guest feedback: " + " | ".join(snippets))
        elif not parts and rest_hits:
            parts.append(rest_hits[0]["document"])

    for h in hits[:4]:
        m = h["metadata"]
        if m.get("chunk_type") == "menu_dish":
            sources.append(f"{m.get('dish_name')} · Menu")
        elif m.get("chunk_type") == "dish_evidence":
            rating = m.get("review_rating")
            r_tag = f" · {rating}★" if rating is not None else ""
            sources.append(f"{m.get('dish_name')} · Review{r_tag}")
        elif m.get("chunk_type") == "restaurant_profile":
            sources.append(f"{m.get('restaurant_name')} · Profile")

    unique_sources = list(dict.fromkeys(sources))
    return " ".join(parts).strip(), unique_sources


def answer_question(
    db: Session,
    restaurant_id: str | None,
    restaurant_slug: str | None,
    restaurant_name: str | None,
    selected_dish: dict[str, Any] | None,
    question: str,
    top_k: int = 6,
) -> dict[str, Any]:
    """Run local ChromaDB + FastEmbed retrieval scoped strictly to the active restaurant."""
    target_id = restaurant_id or restaurant_slug or "mr-biriyaniwala"
    rest = (
        db.query(Restaurant)
        .filter((Restaurant.id == target_id) | (Restaurant.slug == target_id))
        .first()
    )
    resolved_id = rest.id if rest else target_id
    resolved_name = rest.name if rest else (restaurant_name or "DishCheck Restaurant")

    if rest:
        sync_live_restaurant_chunks(db, rest.id)

    collection = get_collection()
    embedder = get_embedder()
    q_vec = next(embedder.embed([question])).tolist()

    hits: list[dict[str, Any]] = []
    seen_ids: set[str] = set()

    # If a specific dish is selected, fetch its exact dish & evidence chunks first
    dish_id = (selected_dish or {}).get("id")
    dish_name = (selected_dish or {}).get("name")
    if dish_id:
        dish_res = collection.query(
            query_embeddings=[q_vec],
            n_results=min(4, top_k),
            where={"$and": [{"restaurant_id": resolved_id}, {"dish_id": dish_id}]},
            include=["documents", "metadatas", "distances"],
        )
        for i, cid in enumerate(dish_res.get("ids", [[]])[0]):
            if cid not in seen_ids:
                seen_ids.add(cid)
                hits.append(
                    {
                        "chunk_id": cid,
                        "distance": round(float(dish_res["distances"][0][i]), 4),
                        "metadata": dish_res["metadatas"][0][i],
                        "document": dish_res["documents"][0][i],
                    }
                )

    # Restaurant-wide semantic search (strict restaurant_id isolation)
    rest_res = collection.query(
        query_embeddings=[q_vec],
        n_results=top_k,
        where={"restaurant_id": resolved_id},
        include=["documents", "metadatas", "distances"],
    )
    for i, cid in enumerate(rest_res.get("ids", [[]])[0]):
        if cid not in seen_ids:
            seen_ids.add(cid)
            hits.append(
                {
                    "chunk_id": cid,
                    "distance": round(float(rest_res["distances"][0][i]), 4),
                    "metadata": rest_res["metadatas"][0][i],
                    "document": rest_res["documents"][0][i],
                }
            )

    answer, sources = _synthesize_grounded_answer(
        question=question,
        restaurant_name=resolved_name,
        selected_dish_name=dish_name,
        hits=hits,
    )

    return {
        "answer": answer,
        "sources": sources,
        "matches": hits[:top_k],
        "restaurant_id": resolved_id,
        "mode": "local_rag",
    }
