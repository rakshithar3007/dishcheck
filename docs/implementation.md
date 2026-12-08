# DishCheck AI RAG — Implementation Plan

## Phase 1: Dataset Audit & Schema Readiness
- **Source Dataset:** `data/synthetic/` (`restaurants.json`, `menu_items.json`, `reviews.jsonl`, `dish_evidence.jsonl`, `test_questions.jsonl`, `expected_answers.jsonl`)
- **Inventory:** 5 Mysuru restaurants, 85 menu items, 180 multi-dish customer reviews, 253 aspect-level evidence claims, and 62 evaluation Q&A pairs.
- **Status:** Completed

---

## Phase 2: Entity-Atomic Chunking & Metadata Indexing
- **Status:** Completed (`python scripts/build_chunks.py` — generated 343 validated chunks in `processed/`)
- **Chosen Strategy:** **Entity-Atomic (Record-Level) Chunking with Rich Metadata Filtering**
  Instead of fixed-size sliding-window token chunking (which splits structured JSON fields or merges multiple dishes/sentiments inside one review), each semantic entity is emitted as a single self-contained chunk with strict filtering metadata.

### Chunk Types & Structure
1. **Restaurant Profile Chunks (`restaurant_profile` — 1 per restaurant, 5 total)**
   - **Fields Combined:** `restaurant_name`, `description`, `cuisine`, `location`, `address`, `opening_hours`, `price_range`, `restaurant_rating`, `qr_code_identifier`.
   - **Metadata:** `chunk_id`, `chunk_type`, `restaurant_id`, `restaurant_name`, `qr_code_identifier`, `data_origin`.
2. **Menu Dish Card Chunks (`menu_dish` — 1 per dish, 85 total)**
   - **Fields Combined:** `restaurant_name`, `dish_name`, `category`, `description`, `ingredients`, `preparation_style`, `spice_level`, `dietary_tags`, `allergen_information`, `price`, `currency`, `availability`.
   - **Metadata:** `chunk_id`, `chunk_type`, `restaurant_id`, `restaurant_name`, `dish_id`, `dish_name`, `category`, `spice_level`, `dietary_tags`, `availability`, `price_inr`, `data_origin`.
3. **Dish-Scoped Evidence Chunks (`dish_evidence` — 1 per claim, 253 total)**
   - **Text Format:** `"[Restaurant Name] — [Dish Name] | Aspect: [evidence_type] | Sentiment: [sentiment] (Confidence: [confidence]) | Evidence: [evidence_text]"` (enriched with parent review date/rating from `reviews.jsonl`).
   - **Metadata:** `chunk_id`, `chunk_type`, `evidence_id`, `review_id`, `restaurant_id`, `restaurant_name`, `dish_id`, `dish_name`, `evidence_type`, `sentiment`, `confidence`, `review_rating`, `review_date`, `data_origin`.

### Why This Strategy Is Optimal for DishCheck
- **Zero Cross-Restaurant / Cross-Dish Leakage:** Every chunk carries `restaurant_id` (and `dish_id` for dish/evidence chunks) so vector retrieval can pre-filter strictly to the active table's restaurant and open dish.
- **Preserves Conflicting Evidence:** Mixed reviews (positive spice + negative portion/oiliness) stay separated into individual aspect claims, allowing balanced RAG synthesis without truncation.
- **Exact Citation Traceability:** Preserves `ev_syn_*`, `dish_*`, and `rev_syn_*` IDs for automated evaluation against `test_questions.jsonl`.

### Output Artifacts (`processed/`)
- `processed/restaurant_chunks.jsonl`
- `processed/menu_chunks.jsonl`
- `processed/evidence_chunks.jsonl`
- `processed/chunks.jsonl` (all 343 chunks combined)
- `processed/chunk_manifest.json` (counts, per-restaurant totals, and validation summary)

---

## Phase 3: Local CPU Embedding & ChromaDB Vector Store
- **Status:** Completed (`python scripts/build_vector_store.py` — embedded and persisted `343` chunks in `data/chroma/`)
- **Embedding Model:** `fastembed` — `BAAI/bge-small-en-v1.5` (384-dim quantized ONNX model running locally on CPU, zero PyTorch, no API key required)
- **Vector Database:** `chromadb` (`PersistentClient`, local SQLite/HNSW persistence with cosine similarity and native metadata pre-filtering)
- **Persistence Path:** [data/chroma/](file:///c:/Users/Rakshitha%20.%20R/dishcheck_frontend/data/chroma/) (collection: `dishcheck_chunks`, `343` vectors)
- **Metadata Stored per Chunk:** `chunk_type`, `restaurant_id`, `restaurant_name`, `dish_id`, `dish_name`, `category`, `sentiment`, `evidence_type`, `evidence_id`, `review_id`, `price_inr`, `availability`, `spice_level`, `dietary_tags`, `review_rating`, `data_origin`
- **Verification Query (`"family thriller"`):** Tested end-to-end against persisted ChromaDB collection (`top_k=5`).
