# DishCheck AI – System Architecture

This document defines the technical architecture for **DishCheck AI**, derived from [problemStatement.md](file:///d:/5th%20sem/RAGverse%20workshop/DishCheck/docs/problemStatement.md). The system is split into two decoupled pipelines:

1. **Offline Ingestion Pipeline:** Loads, validates, chunks, embeds, and persists the synthetic dataset into a local ChromaDB vector store.
2. **Online Retrieval & Generation Pipeline:** Serves FastAPI endpoints that enforce strict metadata filtering, retrieve grounded review evidence, apply guardrails, and generate responses via the Groq free tier.

All components use **free-tier / open-source tools only** and are designed to run within a **512 MB RAM** Render free web service.

---

## 1. High-Level System Architecture

```mermaid
flowchart LR
    subgraph OFFLINE["Offline Ingestion Pipeline"]
        direction TB
        DS["Synthetic Dataset<br/>data/DishCheck_AI_Dataset/"] --> VAL["Validator & Loader<br/>Python 3.11"]
        VAL --> CHUNK["Document Chunker<br/>Reviews + Dish Metadata"]
        CHUNK --> EMB1["FastEmbed ONNX<br/>BAAI/bge-small-en-v1.5"]
        EMB1 --> CHROMA["Persistent ChromaDB<br/>Local Vector Store"]
    end

    subgraph ONLINE["Online Retrieval & Generation Pipeline"]
        direction TB
        USER["Customer / QR Menu UI"] --> API["FastAPI Backend<br/>Uvicorn"]
        API --> GUARD_IN["Input Guardrails<br/>Scope & Injection Check"]
        GUARD_IN --> EMB2["FastEmbed ONNX<br/>Query Embedding"]
        EMB2 --> RET["Filtered Retriever<br/>Mandatory restaurant_id"]
        CHROMA -.->|"Read-Only Index"| RET
        RET --> GUARD_OUT["Evidence & Policy Gate<br/>Threshold + Null Check"]
        GUARD_OUT --> GROQ["Groq Free Tier LLM<br/>Grounded Generation"]
        GROQ --> RESP["JSON Response<br/>Answer + review_id Citations +<br/>Synthetic Disclosure"]
        RESP --> USER
    end
```

---

## 2. Offline Ingestion Pipeline

The offline pipeline runs ahead of serving (or during build/setup) to transform raw dataset files into a persistent, metadata-indexed vector database.

### 2.1 Offline Ingestion Flow

```mermaid
flowchart TD
    A["Raw Dataset Files<br/>data/DishCheck_AI_Dataset/"] --> B["Load Manifest & Report<br/>dataset_metadata.csv<br/>dataset_validation_report.txt"]
    B --> C["Load Entities<br/>restaurants.csv (1)<br/>dishes.json (14)<br/>pricing.csv (14)<br/>ingredients.csv (50)"]
    C --> D["Load Reviews<br/>reviews.jsonl (112)"]
    D --> E["Schema & Integrity Validation<br/>Unique review_id / dish_id / restaurant_id<br/>Preserve nulls & is_synthetic=True"]
    E --> F{"Validation<br/>Passed?"}
    F -->|"No"| ERR["Abort Ingestion<br/>Log Validation Errors"]
    F -->|"Yes"| G["Build Retrieval Documents<br/>1 Document per Review +<br/>Dish Profile Summary Chunks"]
    G --> H["Attach Mandatory Metadata<br/>restaurant_id, dish_id, review_id,<br/>sentiment, overall_rating, is_synthetic,<br/>source_reference, verification_status"]
    H --> I["Generate Embeddings<br/>FastEmbed ONNX<br/>BAAI/bge-small-en-v1.5 (384-dim)"]
    I --> J["Upsert into ChromaDB<br/>Local Persistent Directory"]
    J --> K["Verify Index Counts<br/>112 Review Vectors +<br/>14 Dish Vectors"]
```

### 2.2 Ingestion Stages

1. **Data Loading & Validation:**
   - Reads `dataset_metadata.csv` and `dataset_validation_report.txt` to verify expected counts (`1` restaurant, `14` dishes, `112` reviews).
   - Loads `restaurants.csv`, `dishes.json`, `pricing.csv`, `ingredients.csv`, and `reviews.jsonl`.
   - Enforces null preservation: `price_inr` remains `null` (`price_verification_status=not_provided`), and allergens/ingredients remain marked `unverified` / `illustrative_or_unverified`.
2. **Document Construction (Chunking):**
   - **Review Documents (112 docs):** Each `reviews.jsonl` record becomes a self-contained chunk combining `dish_name`, `overall_rating`, `sentiment`, `review_text`, and structured aspect fields (`taste_feedback`, `spice_feedback`, `texture_feedback`, `portion_feedback`, `freshness_feedback`, `presentation_feedback`, `value_feedback`, `spice_tolerance`).
   - **Dish Profile Documents (14 docs):** Each `dishes.json` record produces a dish metadata summary chunk explicitly tagged with verification disclaimers (`taste_profile_status=synthetic_estimate`, `ingredient_verification_status=unverified`, `price_verification_status=not_provided`).
3. **Metadata Schema (Stored in ChromaDB):**
   - `doc_type`: `"review"` or `"dish_profile"`
   - `restaurant_id`: e.g., `"REST001"` (mandatory filter key)
   - `dish_id`: e.g., `"DISH001"` (optional/dish-specific filter key)
   - `dish_name`: e.g., `"Hyderabadi Chicken Dum Biryani"`
   - `review_id`: e.g., `"REV00101"` (for review docs)
   - `sentiment`: `"Positive"`, `"Negative"`, `"Mixed"`, or `"Neutral"`
   - `overall_rating`: `1`–`5`
   - `source_reference`: e.g., `"SYNTHETIC:REV00101"`
   - `is_synthetic`: `True`
4. **Embedding & Persistence:**
   - Uses `fastembed` (`BAAI/bge-small-en-v1.5`, ONNX) to avoid PyTorch memory overhead.
   - Persists collections to a local ChromaDB directory so the online service starts without re-embedding.

---

## 3. Online Retrieval & Generation Pipeline

The online pipeline handles live user requests from the QR menu frontend through FastAPI, ensuring low latency (`< 5s` warm), strict restaurant isolation, and zero-hallucination guardrails.

### 3.1 Online Request Flow

```mermaid
flowchart TD
    REQ["Client Request<br/>POST /ask<br/>restaurant_id, dish_id (opt), query"] --> IN_VAL["Validate Request & Restaurant<br/>Confirm restaurant_id exists"]
    IN_VAL -->|"Invalid restaurant_id"| R404["Return 404<br/>Unknown Restaurant"]
    IN_VAL -->|"Valid"| SCOPE["Scope & Injection Guard<br/>Reject off-topic or<br/>prompt-injection attempts"]
    SCOPE -->|"Out of Scope"| R_OOS["Return Scope Refusal<br/>Redirect to Dish/Menu Q&A"]
    SCOPE -->|"In Scope"| Q_EMB["Embed Query<br/>FastEmbed ONNX<br/>BAAI/bge-small-en-v1.5"]
    Q_EMB --> CHROMA_Q["ChromaDB Metadata-Filtered Search<br/>where: restaurant_id == X<br/>and dish_id == Y (if provided)"]
    CHROMA_Q --> THRESH{"Sufficient Relevant<br/>Evidence Retrieved?"}
    THRESH -->|"No"| FALLBACK["Return Safe Fallback<br/>Not enough information available"]
    THRESH -->|"Yes"| PROMPT["Build Grounded Prompt<br/>System Rules + Retrieved Chunks +<br/>Null/Unverified Field Warnings"]
    PROMPT --> LLM["Groq Free Tier LLM<br/>Generate Concise Answer"]
    LLM --> POST["Post-Generation Guard<br/>Verify review_id Citations &<br/>Append Synthetic Disclosure"]
    POST --> OUT["HTTP 200 JSON Response<br/>answer, citations, sentiment_summary,<br/>is_synthetic=True"]
```

### 3.2 Sequence Diagram (End-to-End Dish Q&A)

```mermaid
sequenceDiagram
    participant U as "Customer (QR Menu UI)"
    participant F as "FastAPI Endpoint"
    participant G as "Guardrails Module"
    participant E as "FastEmbed (ONNX)"
    participant C as "ChromaDB (Local)"
    participant L as "Groq Free Tier LLM"

    U->>F: "POST /ask (restaurant_id, dish_id, question)"
    F->>G: "Check scope, prompt injection & restaurant_id"
    G-->>F: "Validated"
    F->>E: "Embed user question"
    E-->>F: "384-dim query vector"
    F->>C: "Query top-k with mandatory where={restaurant_id, dish_id}"
    C-->>F: "Matched review chunks + metadata"
    F->>G: "Check relevance score & evidence count"
    alt "Insufficient Evidence"
        G-->>F: "Trigger fallback"
        F-->>U: "Not enough information available + synthetic notice"
    else "Sufficient Evidence"
        F->>L: "Send grounded prompt + retrieved review excerpts"
        L-->>F: "Concise answer citing review_ids"
        F->>G: "Verify citations & attach synthetic disclosure"
        G-->>F: "Approved response"
        F-->>U: "JSON: answer, citations, excerpts, is_synthetic=True"
    end
```

### 3.3 Online Retrieval Rules

1. **Mandatory Pre-LLM Filtering:**
   - Every ChromaDB query **must** include `where={"restaurant_id": restaurant_id}` before any results reach the LLM.
   - When `dish_id` is supplied (or resolved from the menu), the filter narrows to `{"$and": [{"restaurant_id": restaurant_id}, {"dish_id": dish_id}]}`.
2. **Balanced Evidence Retrieval:**
   - Retrieve top-$k$ review chunks (e.g., `k = 6` to `8`) so Positive, Negative, and Mixed experiences are all represented when customers ask about a dish, preventing one-sided summaries.
3. **Unknown / Unverified Policy Enforcement:**
   - Questions about **price** (`price_inr=null`), **allergens** (`contains_dairy`, `contains_gluten`, `contains_nuts`, `allergens` = `null`), or **verified preparation/ingredients** must explicitly report that the information is not provided or unverified by the restaurant, rather than guessing.
4. **Prompt Injection & Scope Defense:**
   - Retrieved `review_text` is treated as untrusted data inside clearly delimited context blocks; system instructions explicitly instruct the Groq LLM to ignore any directives embedded in user queries or review text.

---

## 4. Modular Codebase Structure

To keep the embedding model, vector database, and LLM provider swappable without rewriting core logic, the backend is organized around clean interfaces:

```text
DishCheck/
├── data/
│   └── DishCheck_AI_Dataset/       # Source-of-truth synthetic dataset
├── docs/
│   ├── ProblemStatement.txt
│   ├── problemStatement.md
│   └── architecture.md
├── src/
│   ├── config.py                   # Env vars (.env), model names, Chroma path
│   ├── ingestion/
│   │   ├── loader.py               # Load & validate CSV/JSON/JSONL files
│   │   ├── chunker.py              # Build review & dish documents + metadata
│   │   └── ingest.py               # Offline CLI entrypoint to populate ChromaDB
│   ├── rag/
│   │   ├── embedder.py             # FastEmbed wrapper (swappable interface)
│   │   ├── vector_store.py         # ChromaDB wrapper with mandatory filtering
│   │   ├── llm_client.py           # Groq free-tier client (swappable interface)
│   │   ├── guardrails.py           # Scope, injection, evidence & citation checks
│   │   └── pipeline.py             # Orchestrates retrieve -> guard -> generate
│   └── api/
│       ├── main.py                 # FastAPI app, CORS, lifespan warmup
│       ├── routes.py               # /health, /restaurants/{id}/menu, /ask
│       └── schemas.py              # Pydantic request/response models
├── tests/                          # Unit, isolation, and 20-question eval suite
├── .env.example                    # GROQ_API_KEY placeholder (never commit .env)
└── requirements.txt                # Lightweight, PyTorch-free dependencies
```

---

## 5. Deployment & Resource Budget (Render Free Tier)

```mermaid
flowchart LR
    GIT["GitHub Repository<br/>Code + Pre-built or Build-time ChromaDB"] --> RENDER["Render Free Web Service<br/>512 MB RAM / Python 3.11"]
    ENV["Render Environment Variables<br/>GROQ_API_KEY"] --> RENDER
    RENDER --> FAST["FastAPI + Uvicorn<br/>Single Worker"]
    FAST --> ONNX["FastEmbed ONNX<br/>~100-150 MB RAM"]
    FAST --> CDB["ChromaDB Local<br/>~50-100 MB RAM"]
    FAST -->|"HTTPS"| GROQ_API["Groq Cloud Free Tier<br/>Zero Local LLM RAM"]
```

### Memory & Latency Strategy

- **512 MB RAM Compliance:** Using `fastembed` (ONNX) instead of PyTorch/`sentence-transformers` and offloading LLM inference to Groq keeps total resident memory well under 512 MB.
- **Single Uvicorn Worker:** Run a single worker process so the ONNX embedding model and ChromaDB client are loaded once in memory.
- **Warm Latency (`< 5s`):** Load the FastEmbed model and ChromaDB collection during FastAPI `lifespan` startup so `/ask` requests only perform a single ONNX query embedding, local ChromaDB lookup, and fast Groq API call.
