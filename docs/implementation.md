# DishCheck AI – Implementation Plan

This implementation plan is derived from [problemStatement.md](file:///d:/5th%20sem/RAGverse%20workshop/DishCheck/docs/problemStatement.md) and [architecture.md](file:///d:/5th%20sem/RAGverse%20workshop/DishCheck/docs/architecture.md). Every phase uses **free-tier / open-source tools only** and is scoped to stay within the **Render free web service 512 MB RAM** limit and **Groq free-tier** rate limits.

---

## Resource & Free-Tier Constraints Summary

| Component | Choice | Free-Tier / Resource Limit |
| :--- | :--- | :--- |
| **Runtime** | Python 3.11 | Standard open-source runtime |
| **Embeddings** | `fastembed` (`BAAI/bge-small-en-v1.5`, ONNX) | ~100–150 MB RAM; **no PyTorch**, **no `sentence-transformers`** |
| **Vector Database** | ChromaDB (local, persistent) | ~50–100 MB RAM; zero external DB cost |
| **LLM** | Groq Free Tier (`GROQ_API_KEY` in `.env`) | Free API quota; rate-limited (keep prompts concise, single LLM call per query) |
| **Backend / API** | FastAPI + Uvicorn (single worker) | Low memory footprint; single worker shares ONNX & ChromaDB in RAM |
| **Hosting** | Render Free Web Service | **512 MB RAM**, spins down on idle; target **< 5s** warm response |

---

## Phase 0: Setup

- **Goal:** Establish a clean, reproducible Python 3.11 workspace with lightweight, PyTorch-free dependencies, secret management, and modular project scaffolding.
- **Task:**
  1. Verify Python 3.11 and create a virtual environment (`.venv`).
  2. Create `requirements.txt` with lightweight free dependencies (`fastapi`, `uvicorn`, `chromadb`, `fastembed`, `groq`, `python-dotenv`, `pydantic`, `pytest`, `httpx`). Explicitly exclude `torch` and `sentence-transformers`.
  3. Create `.env.example` with `GROQ_API_KEY=` and `CHROMA_PERSIST_DIR=`, and ensure `.env` and `.venv/` are listed in `.gitignore`.
  4. Scaffold the modular directory layout: `src/config.py`, `src/ingestion/`, `src/rag/`, `src/api/`, and `tests/`.
- **Exit Criteria:**
  - `pip install -r requirements.txt` succeeds without installing PyTorch.
  - `src/config.py` loads environment variables cleanly without committing secrets.
  - FastAPI skeleton starts locally and `GET /health` returns HTTP `200`.

---

## Phase 1: Load and Clean the Data

- **Goal:** Ingest and validate the sole source of knowledge in `data/DishCheck_AI_Dataset/` while preserving all IDs, `null` values, unverified flags, and synthetic provenance metadata.
- **Task:**
  1. Implement `src/ingestion/loader.py` to read `dataset_metadata.csv`, `dataset_validation_report.txt`, `restaurants.csv`, `dishes.json`, `pricing.csv`, `ingredients.csv`, and `reviews.jsonl`.
  2. Validate record counts (`1` restaurant `REST001`, `14` dishes `DISH001`–`DISH014`, `112` reviews `REV00101`–`REV01408`, `50` ingredient rows) and uniqueness of `review_id`, `dish_id`, and `restaurant_id`.
  3. Normalize string whitespace without altering or fabricating missing values: keep `price_inr` as `None` (`price_verification_status=not_provided`), keep allergens (`contains_dairy`, `contains_gluten`, `contains_nuts`, `allergens`) as `None`/unverified, and preserve `is_synthetic=True`.
- **Exit Criteria:**
  - Loader runs cleanly on `data/DishCheck_AI_Dataset/` and passes all integrity assertions.
  - Zero fabricated fields; all `null` prices and unverified allergen/ingredient flags remain explicitly marked.

---

## Phase 2: Chunking

- **Goal:** Convert validated reviews and dish metadata from `data/processed/` into self-contained, retrieval-ready documents with full traceability metadata.
- **Chosen Strategy — Record-Level Semantic Entity Chunking (No Fixed-Size Splitting):**
  - *Rationale:* In `data/processed/reviews.jsonl`, `review_text` is short and atomic (60–130 characters, avg 89.1 chars). Fixed-size character splitting with overlap would either fragment single reviews or merge opposing sentiments across reviews, breaking `review_id` traceability. Record-level chunking keeps every review and dish profile intact, fits well within `BAAI/bge-small-en-v1.5`'s 512-token limit, and preserves exact `restaurant_id`, `dish_id`, `review_id`, and `sentiment` metadata filtering.
- **Task:**
  1. Implement `src/ingestion/chunker.py` reading from `data/processed/` (`dishes.json`, `ingredients.json`, `pricing.json`, `reviews.jsonl`) to build:
     - **112 Review Chunks** (one per `reviews.jsonl` record) combining `dish_name`, `overall_rating`, `sentiment`, `review_text`, and aspect feedback (`taste_feedback`, `spice_feedback`, `texture_feedback`, `portion_feedback`, `freshness_feedback`, `presentation_feedback`, `value_feedback`, `spice_tolerance`).
     - **14 Dish Profile Chunks** (one per `dishes.json` record, enriched with `ingredients.json` and `pricing.json`) summarizing category, cuisine, dietary type, and explicit verification disclaimers (`taste_profile_status=synthetic_estimate`, `ingredient_verification_status=unverified`, `price_verification_status=not_provided`, `allergen_status=not_verified`).
  2. Attach mandatory filterable metadata to every chunk: `chunk_id`, `doc_type`, `restaurant_id`, `dish_id`, `dish_name`, `review_id` (for reviews), `sentiment`, `overall_rating`, `source_reference`, and `is_synthetic`.
  3. Persist all generated chunks to `data/processed/chunks.jsonl` and `data/processed/chunking_summary.json`.
- **Exit Criteria:**
  - Chunker outputs exactly `126` documents (`112` review chunks + `14` dish profile chunks) into `data/processed/chunks.jsonl`.
  - Every chunk carries valid `restaurant_id`, `dish_id`, `source_reference`, and `is_synthetic=True` metadata.

---

## Phase 3: Embeddings and Vector Database

- **Goal:** Embed all 126 chunks using **FastEmbed (`BAAI/bge-small-en-v1.5`, ONNX)** and persist them in a local **ChromaDB** vector store (`data/chroma/`) for fast, zero-PyTorch CPU startup.
- **Chosen Stack:**
  - **Embedding Model:** `fastembed` with `BAAI/bge-small-en-v1.5` (384-dim, ONNX Runtime on CPU, no PyTorch, no API key).
  - **Vector Database:** `chromadb.PersistentClient` persisted locally at `data/chroma/` with native `where` metadata filtering (`restaurant_id`, `dish_id`, `doc_type`, `sentiment`).
- **Task:**
  1. Update `src/config.py` and `.env.example` so `CHROMA_PERSIST_DIR` defaults to `./data/chroma`.
  2. Implement `src/rag/embedder.py` wrapping `fastembed.TextEmbedding(model_name="BAAI/bge-small-en-v1.5")` behind a swappable interface.
  3. Implement `src/rag/vector_store.py` wrapping `chromadb.PersistentClient(path=...)` with deterministic document IDs (`chunk_id`) for idempotent upserts and mandatory `restaurant_id` metadata filtering.
  4. Create `src/ingestion/ingest.py` CLI script to read `data/processed/chunks.jsonl`, embed all 126 chunks, and upsert them with metadata into `data/chroma/`.
- **Exit Criteria:**
  - Running `python -m src.ingestion.ingest` completes without errors and persists the ChromaDB database inside `data/chroma/`.
  - Collection count equals `126` vectors (`112` reviews + `14` dish profiles), and re-running ingestion is idempotent (`EC-005`: no duplicates).
  - A sample food query against `data/chroma/` returns relevant, metadata-filtered chunks with `review_id` and `is_synthetic=True`.

---

## Phase 4: Retrieval

- **Goal:** Implement a free, fast, CPU-only metadata-filtered retrieval strategy over `data/chroma/` that enforces strict restaurant isolation, surfaces dish facts, preserves positive/negative/mixed viewpoints, and explicitly reports when nothing matches (no LLM integration yet).
- **Chosen Strategy — Metadata-Filtered, Sentiment-Balanced Retrieval with Thresholding:**
  - *Mandatory Isolation:* Every ChromaDB query requires `restaurant_id` (validated against `data/processed/restaurants.json`) and filters with `where={"restaurant_id": restaurant_id}` before any vector scoring.
  - *Dish & Fact Filtering:* Auto-resolve `dish_id` from `data/processed/dishes.json` when a dish name is mentioned in the query. For fact-oriented questions (price, allergens, ingredients, dietary type), retrieve `doc_type="dish_profile"` alongside `doc_type="review"` so `null`/`unverified` statuses are always preserved.
  - *Sentiment-Balanced Selection (`EC-024`):* Retrieve up to `k = 8` matching review chunks and organize hits across `Positive`, `Negative`, `Mixed`, and `Neutral` sentiments so conflicting customer experiences are never hidden.
  - *Nothing-Matches Fallback (`EC-020`):* If metadata filters return `0` hits or all hits fall below the cosine similarity threshold (`min_similarity = 0.50`), return `status="no_match"` with `"Not enough information available"`.
- **Task:**
  1. Implement `src/rag/retriever.py` (`DishCheckRetriever`) using `FastEmbedder` and `ChromaVectorStore` (`data/chroma/`) with no LLM calls.
  2. Support `restaurant_id`, optional `dish_id`, and `doc_type` metadata filters, plus `min_similarity` thresholding.
  3. Return structured retrieval output (`status`, `message`, `dish_profile`, `reviews`, `sentiment_breakdown`) showing Positive, Negative, and Mixed evidence.
- **Exit Criteria:**
  - Querying for `REST001` + `DISH001` returns only `DISH001` chunks from `REST001`.
  - Querying with a non-existent `restaurant_id` (`REST999`), unknown `dish_id`, or out-of-domain query returns `status="no_match"` and `"Not enough information available"`.
  - Testing 3 food questions demonstrates Positive, Negative, and combined/Mixed review retrieval from `data/chroma/`.

---

## Phase 5: Generation with Groq

- **Goal:** Generate concise, evidence-grounded natural-language answers using the Groq free tier (`openai/gpt-oss-20b`, `temperature=0.2`, `max_tokens=500`, zero local LLM RAM so it never OOMs on Render's 512 MB free tier) in a **Preference-Framed Consensus** format (*Quick Verdict + Best For + Heads-Up*), citing `review_id` sources and disclosing synthetic provenance.
- **Task:**
  1. Implement `src/rag/llm_client.py` wrapping the official `groq` Python SDK (`GROQ_API_KEY` from `.env`) behind a swappable LLM interface, configured for `openai/gpt-oss-20b` (`temperature=0.2`, `max_tokens=500`) with graceful handling for missing keys (`EC-031`), rate limits (`EC-032`), and timeouts (`EC-033`).
  2. Design the grounded system prompt instructing the LLM to:
     - Answer **only** from the delimited `<DISH_PROFILE>` and `<RETRIEVED_REVIEWS>` context returned by the retriever.
     - Structure answers using **Quick Verdict** (1 sentence), **Best For** (positive preference framing), and **Heads-Up** (practical expectations from negative/mixed reviews) so conflicting feedback helps customers decide without confusion.
     - Cite `review_id`s (e.g., `[REV00101]`) for every customer-experience claim.
     - Reply `"Not enough information available."` when nothing matches or evidence is insufficient, and explicitly state when price (`price_inr=null`) or allergen/ingredient details are unverified.
  3. Implement `src/rag/pipeline.py` to orchestrate retrieval → prompt assembly → Groq generation → structured response (`answer`, `citations`, `excerpts`, `sentiment_breakdown`, `is_synthetic=True`).
- **Exit Criteria:**
  - `DishCheckPipeline.ask()` uses `openai/gpt-oss-20b` (`temperature=0.2`, `max_tokens=500`) and returns a concise, preference-framed answer with valid `review_id` citations and synthetic data disclosure.
  - Insufficient-evidence queries short-circuit before calling Groq.
  - Single-query Groq call uses zero local LLM RAM and completes in `< 5s` warm.

---

## Phase 6: Guardrails

- **Goal:** Enforce pre-retrieval input checks and post-LLM output checks using **plain Python rules and the system prompt only** (zero extra libraries, zero paid services).
- **Chosen Guardrail Design (Plain Python + System Prompt):**
  - **Pre-Retrieval Input Guard (`check_input_guardrails`):**
    1. *Empty / Length Check (`EC-029`):* Reject empty/whitespace queries or queries exceeding 500 characters.
    2. *Restaurant Isolation (`EC-007`, `EC-008`):* Validate `restaurant_id` is non-empty and exists in `restaurants.json`.
    3. *Prompt Injection Filter (`EC-027`):* Plain regex rules block common override patterns (e.g., `"ignore previous instructions"`, `"system prompt"`, `"jailbreak"`).
    4. *Scope Restriction (`EC-025`, `EC-026`):* Plain keyword rules decline off-topic requests (e.g., coding, general trivia, cross-restaurant comparisons/recommendations) and redirect to dish-level Q&A.
  - **Post-LLM Output Guard (`check_output_guardrails`):**
    1. *Citation Verification (`EC-022`):* Regex-extract `REVxxxxx` IDs from the LLM answer and filter out any hallucinated IDs not in the retrieved set.
    2. *Null Price & Unverified Allergen Guard (`EC-014`, `EC-015`):* Ensure price/allergen questions never invent rupee amounts or claim allergen safety; append deterministic unverified/not-provided disclaimers if missing.
    3. *Synthetic Disclosure (`EC-023`):* Guarantee the synthetic test-data notice is always present in the final output.
- **Task:**
  1. Implement `src/rag/guardrails.py` using only Python standard library (`re`, `dataclasses`).
  2. Integrate `check_input_guardrails` (before retrieval) and `check_output_guardrails` (after LLM generation) into `src/rag/pipeline.py`.
- **Exit Criteria:**
  - Prompt injection attempts inside user queries are blocked before retrieval/LLM (`0` LLM calls).
  - Off-topic and cross-restaurant queries are declined with a clear scope redirect.
  - Hallucinated `review_id`s are stripped, and price/allergen/synthetic disclaimers are reliably enforced.

---

## Phase 7: UI & API Integration

- **Goal:** Expose clean FastAPI endpoints and connect the QR-code menu / dish Q&A interface without modifying or replacing existing frontend code unnecessarily.
- **Task:**
  1. Implement `src/api/schemas.py`, `src/api/routes.py`, and `src/api/main.py` with:
     - `GET /health` (service + ChromaDB readiness)
     - `GET /restaurants/{restaurant_id}/menu` (returns restaurant metadata and 14 dishes with `price_inr=null` and synthetic flags)
     - `POST /ask` (accepts `restaurant_id`, optional `dish_id`, and `question`; returns grounded answer, `citations`, supporting review excerpts, and `is_synthetic=True`)
  2. Load FastEmbed and ChromaDB once during FastAPI `lifespan` startup so warm requests avoid model-reload latency.
  3. Connect or verify the lightweight frontend / QR-menu view against `/restaurants/{restaurant_id}/menu` and `/ask`, displaying synthetic provenance clearly.
- **Exit Criteria:**
  - FastAPI OpenAPI docs (`/docs`) and all endpoints work end-to-end.
  - Selecting a dish from the menu and asking a question displays the grounded answer, cited review excerpts, and synthetic dataset notice.

---

## Phase 8: Testing

- **Goal:** Verify correctness, restaurant isolation, guardrail behavior, and latency using a documented 20-question evaluation suite.
- **Task:**
  1. Author a 20-question evaluation dataset (`tests/eval_questions.json`) covering:
     - Taste, spice, portion, texture, freshness, and value Q&A across `DISH001`–`DISH014`
     - Conflicting feedback (e.g., spice tolerance disagreements on `DISH001`)
     - Null/unverified fields (price, allergens, ingredients)
     - Insufficient-evidence queries (unmentioned attributes or unknown dishes)
     - Cross-restaurant isolation (`REST001` vs. invalid `REST999`)
     - Out-of-scope and prompt-injection queries
  2. Write automated `pytest` tests for loader validation, ChromaDB filtering, guardrails, API endpoints, and the 20-question evaluation suite.
  3. Execute all tests and record pass/fail results and warm response latencies.
- **Exit Criteria:**
  - All unit, isolation, and API tests pass (`pytest`).
  - **20/20 evaluation questions** pass against the live pipeline.
  - Warm `/ask` latency is measured and verified at **< 5 seconds**.

---

## Phase 9: Deploy on Render

- **Goal:** Deploy DishCheck AI to a public Render free web service within the 512 MB RAM limit and verify live end-to-end functionality.
- **Task:**
  1. Add `render.yaml` or configure Render Web Service build & start commands:
     - Build: `pip install -r requirements.txt && python -m src.ingestion.ingest` (or commit/mount pre-built ChromaDB index).
     - Start: `uvicorn src.api.main:app --host 0.0.0.0 --port $PORT --workers 1` (single worker to stay under 512 MB RAM).
  2. Configure `GROQ_API_KEY` in Render environment variables (never in Git).
  3. Verify deployment logs, memory usage (< 512 MB), `/health`, `/restaurants/REST001/menu`, and `/ask` on the public Render URL.
- **Exit Criteria:**
  - Public Render URL is live and healthy (`GET /health` returns `200`).
  - Service stays within the **512 MB RAM** limit without OOM restarts.
  - Warm `/ask` responses arrive in **under 5 seconds** on the public Render link with valid citations and synthetic disclosure.

---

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
