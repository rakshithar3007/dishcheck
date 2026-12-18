"""Phase 2 RAG Chunking Pipeline: Entity-Atomic + Metadata-Indexed Chunks.

Reads structured restaurant, menu, review, and dish evidence data from
`data/synthetic/` and writes validated JSONL chunk files into `processed/`.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

BASE_DIR = Path(__file__).resolve().parent.parent.parent
DATA_DIR = BASE_DIR / "data" / "synthetic"
PROCESSED_DIR = BASE_DIR / "data" / "processed"


def load_json(path: Path) -> list[dict[str, Any]]:
    return json.loads(path.read_text(encoding="utf-8"))


def load_jsonl(path: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line:
            rows.append(json.loads(line))
    return rows


def write_jsonl(path: Path, records: list[dict[str, Any]]) -> None:
    lines = [json.dumps(rec, ensure_ascii=False) for rec in records]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def build_restaurant_chunks(restaurants: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Build 1 self-contained profile chunk per restaurant."""
    chunks: list[dict[str, Any]] = []
    for r in restaurants:
        rid = r["restaurant_id"]
        name = r["restaurant_name"]
        text = (
            f"Restaurant: {name} | Cuisine: {r.get('cuisine', '')} | "
            f"Location: {r.get('location', '')} ({r.get('address', '')}) | "
            f"Hours: {r.get('opening_hours', '')} | "
            f"Price Range: {r.get('price_range', '')} | "
            f"Rating: {r.get('restaurant_rating', '')}/5. "
            f"About: {r.get('description', '')}"
        ).strip()
        chunks.append(
            {
                "chunk_id": f"chunk_rest_{rid}",
                "chunk_type": "restaurant_profile",
                "text": text,
                "metadata": {
                    "restaurant_id": rid,
                    "restaurant_name": name,
                    "qr_code_identifier": r.get("qr_code_identifier"),
                    "cuisine": r.get("cuisine"),
                    "price_range": r.get("price_range"),
                    "restaurant_rating": r.get("restaurant_rating"),
                    "data_origin": r.get("data_origin", "synthetic"),
                },
            }
        )
    return chunks


def build_menu_chunks(
    menu_items: list[dict[str, Any]],
    rest_map: dict[str, dict[str, Any]],
) -> list[dict[str, Any]]:
    """Build 1 atomic dish card chunk per menu item."""
    chunks: list[dict[str, Any]] = []
    for d in menu_items:
        rid = d["restaurant_id"]
        rname = rest_map.get(rid, {}).get("restaurant_name", rid)
        ingredients = ", ".join(d.get("ingredients") or [])
        dietary = ", ".join(d.get("dietary_tags") or [])
        avail_text = "Available" if d.get("availability", True) else "Unavailable"
        text = (
            f"Restaurant: {rname} | Dish: {d['dish_name']} | Category: {d.get('category', '')} | "
            f"Price: {d.get('currency', 'INR')} {d.get('price', '')} | Status: {avail_text} | "
            f"Spice Level: {d.get('spice_level', 'Unspecified')} | "
            f"Preparation: {d.get('preparation_style', '')} | "
            f"Dietary Tags: {dietary or 'None listed'}. "
            f"Description: {d.get('description', '')} "
            f"Ingredients: {ingredients or 'Not specified'}. "
            f"Allergens: {d.get('allergen_information', 'Not specified')}"
        ).strip()
        chunks.append(
            {
                "chunk_id": f"chunk_menu_{d['dish_id']}",
                "chunk_type": "menu_dish",
                "text": text,
                "metadata": {
                    "restaurant_id": rid,
                    "restaurant_name": rname,
                    "dish_id": d["dish_id"],
                    "dish_name": d["dish_name"],
                    "category": d.get("category"),
                    "price_inr": d.get("price"),
                    "availability": bool(d.get("availability", True)),
                    "spice_level": d.get("spice_level"),
                    "dietary_tags": d.get("dietary_tags") or [],
                    "data_origin": d.get("data_origin", "synthetic"),
                },
            }
        )
    return chunks


def build_evidence_chunks(
    evidence_rows: list[dict[str, Any]],
    rest_map: dict[str, dict[str, Any]],
    review_map: dict[str, dict[str, Any]],
) -> list[dict[str, Any]]:
    """Build 1 aspect-scoped evidence chunk per dish_evidence claim."""
    chunks: list[dict[str, Any]] = []
    for ev in evidence_rows:
        rid = ev["restaurant_id"]
        rname = rest_map.get(rid, {}).get("restaurant_name", rid)
        parent_rev = review_map.get(ev["review_id"], {})
        text = (
            f"{rname} — {ev['dish_name']} | Aspect: {ev.get('evidence_type', 'general')} | "
            f"Sentiment: {ev.get('sentiment', 'neutral')} | "
            f"Evidence: {ev['evidence_text']}"
        ).strip()
        chunks.append(
            {
                "chunk_id": f"chunk_ev_{ev['evidence_id']}",
                "chunk_type": "dish_evidence",
                "text": text,
                "metadata": {
                    "evidence_id": ev["evidence_id"],
                    "review_id": ev["review_id"],
                    "restaurant_id": rid,
                    "restaurant_name": rname,
                    "dish_id": ev["dish_id"],
                    "dish_name": ev["dish_name"],
                    "evidence_type": ev.get("evidence_type"),
                    "sentiment": ev.get("sentiment"),
                    "confidence": ev.get("confidence"),
                    "review_rating": parent_rev.get("review_rating"),
                    "review_date": parent_rev.get("review_date"),
                    "data_origin": ev.get("data_origin", "synthetic"),
                },
            }
        )
    return chunks


def main() -> None:
    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)

    restaurants = load_json(DATA_DIR / "restaurants.json")
    menu_items = load_json(DATA_DIR / "menu_items.json")
    reviews = load_jsonl(DATA_DIR / "reviews.jsonl")
    evidence_rows = load_jsonl(DATA_DIR / "dish_evidence.jsonl")

    rest_map = {r["restaurant_id"]: r for r in restaurants}
    review_map = {rev["review_id"]: rev for rev in reviews}

    rest_chunks = build_restaurant_chunks(restaurants)
    menu_chunks = build_menu_chunks(menu_items, rest_map)
    evidence_chunks = build_evidence_chunks(evidence_rows, rest_map, review_map)
    all_chunks = rest_chunks + menu_chunks + evidence_chunks

    seen_ids: set[str] = set()
    per_restaurant: dict[str, dict[str, int]] = {}
    for ch in all_chunks:
        cid = ch["chunk_id"]
        assert cid not in seen_ids, f"Duplicate chunk_id: {cid}"
        assert ch["text"], f"Empty chunk text: {cid}"
        rid = ch["metadata"]["restaurant_id"]
        assert rid, f"Missing restaurant_id on {cid}"
        seen_ids.add(cid)
        bucket = per_restaurant.setdefault(rid, {"restaurant_profile": 0, "menu_dish": 0, "dish_evidence": 0, "total": 0})
        bucket[ch["chunk_type"]] += 1
        bucket["total"] += 1

    write_jsonl(PROCESSED_DIR / "restaurant_chunks.jsonl", rest_chunks)
    write_jsonl(PROCESSED_DIR / "menu_chunks.jsonl", menu_chunks)
    write_jsonl(PROCESSED_DIR / "evidence_chunks.jsonl", evidence_chunks)
    write_jsonl(PROCESSED_DIR / "chunks.jsonl", all_chunks)

    manifest = {
        "strategy": "entity_atomic_metadata_indexed",
        "source_dir": "data/synthetic",
        "counts": {
            "restaurant_profile": len(rest_chunks),
            "menu_dish": len(menu_chunks),
            "dish_evidence": len(evidence_chunks),
            "total_chunks": len(all_chunks),
        },
        "per_restaurant": per_restaurant,
    }
    (PROCESSED_DIR / "chunk_manifest.json").write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    print("CHUNK_BUILD_COMPLETE:", json.dumps(manifest["counts"]))


if __name__ == "__main__":
    main()
