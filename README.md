# DishCheck — Ask Before You Order
*Curated Dining Experience for **Saffron & Spice — Every Flavour Has a Story***

DishCheck is a full-stack, AI-powered restaurant dining, menu-exploration, and ordering platform built with **FastAPI**, **SQLAlchemy** (**PostgreSQL** / **SQLite**), **ChromaDB**, **FastEmbed** (`BAAI/bge-small-en-v1.5`), **Groq LLM**, **LangGraph**, **Three.js**, and vanilla **HTML/CSS/JavaScript**.

---

## Project Folder Structure

```text
dishcheck_frontend/
├── frontend/                       # Customer & Admin web interfaces (mounted by backend/app.py)
│   ├── index.html                  # Main customer SPA
│   ├── css/                        # style.css (responsive UI), waiter-3d.css (3D waiter layout)
│   ├── js/
│   │   ├── core/                   # main.js (menu, cart, checkout, reviews), restaurants.js
│   │   ├── services/               # dishcheck-order-service.js, dishcheck-ai-service.js
│   │   ├── chatbot/                # dishcheck-ai.js (AI panel, Smart Dining checklist, meal proposals)
│   │   └── waiter/                 # Three.js 3D waiter (scene, animations, greeting, voice STT/TTS)
│   ├── admin/                      # Admin login, forgot-password, and management dashboard
│   ├── public/                     # Dish & hero photography + DishCheck_Waiter_v2.fbx 3D model
│   └── media/                      # Hero & dish video/image previews
│
├── backend/                        # Production FastAPI backend
│   ├── app.py                      # FastAPI entrypoint, static mounts, lifespan & RAG warm-up
│   ├── config.py                   # Environment settings
│   ├── database.py                 # SQLAlchemy engine, sessions & additive schema extensions
│   ├── models.py                   # 13 ORM models (Restaurant, Dish, Order, DishReview, DishEvidence, SmartDiningSession, etc.)
│   ├── schemas.py                  # Pydantic v2 request/response schemas
│   ├── auth.py                     # bcrypt + HS256 JWT + RBAC permissions
│   ├── audit.py                    # Admin audit logging
│   ├── seed.py                     # Database & 11-category knowledge base seeding
│   ├── expanded_menu_data.py       # Expanded 61-dish menu dataset
│   ├── api/                        # agent_routes.py, smart_dining_routes.py
│   ├── routes/                     # public.py, admin_auth.py, admin_dashboard.py, admin_menu.py, admin_operations.py
│   ├── agents/                     # autonomous_waiter.py, dining_agent.py, smart_dining_orchestrator.py, agent_tools.py, safety_guard.py
│   ├── services/                   # rag_service.py, knowledge_builder.py, payment_service.py
│   ├── migrations/                 # Alembic database migrations
│   └── uploads/                    # Uploaded dish & review images
│
├── src/                            # Standalone Phase 0–6 RAG package (used by tests/phases/)
├── data/
│   ├── raw/                        # Raw DishCheck_AI_Dataset CSV/JSON files
│   ├── synthetic/                  # Synthetic menu, review & evidence datasets
│   ├── processed/                  # Cleaned JSON/JSONL chunks (chunks.jsonl, etc.)
│   └── chroma/                     # Persistent ChromaDB vector database
│
├── scripts/
│   ├── indexing/                   # build_chunks.py, build_vector_store.py, diagnose_chromadb.py
│   └── maintenance/                # generate_waiter_glb.py, process.sh
│
├── tests/
│   ├── api/                        # Public & Admin API tests
│   ├── rag/                        # RAG evaluation & expanded menu retrieval tests
│   ├── agent/                      # Agentic AI, Smart Dining & Autonomous Waiter tests
│   └── phases/                     # Phase 0–6 standalone RAG tests
│
├── docs/                           # Architecture, problem statement & implementation notes
├── dishcheck.db                    # Local SQLite development database
├── alembic.ini                     # Alembic migration configuration
├── .env.example                    # Environment variable template
└── requirements.txt                # Python dependencies
```

---

## Setup & Configuration

### 1. Environment Variables
Copy `.env.example` to `.env` and configure:
- `DATABASE_URL`: `sqlite+pysqlite:///./dishcheck.db` (local) or `postgresql+psycopg2://...` (PostgreSQL / Render)
- `GROQ_API_KEY` & `GROQ_MODEL`: Groq API key and model name
- `CHROMA_PERSIST_DIR`: `./data/chroma`
- `EMBEDDING_MODEL`: `BAAI/bge-small-en-v1.5`
- `DATASET_DIR`: `./data/raw`
- `JWT_SECRET_KEY`: Long random secret key for Admin JWT sessions
- `PAYMENT_MODE`: `demo` or `razorpay`

### 2. Install Backend Dependencies
```powershell
pip install -r requirements.txt
```

### 3. Database & ChromaDB Setup
The application automatically initializes missing tables/columns (`ensure_schema_extensions`), seeds the menu & 11-category `DishEvidence` records (`seed_database`), and warms up ChromaDB in the background at startup. To seed manually:
```powershell
$env:DATABASE_URL="sqlite+pysqlite:///./dishcheck.db"
python -m backend.seed
```

### 4. Frontend Setup
No separate Node/npm build step is required. All frontend assets under `frontend/` are served directly by FastAPI (`backend/app.py`).

---

## Running the Application
```powershell
$env:DATABASE_URL="sqlite+pysqlite:///./dishcheck.db"
uvicorn backend.app:app --reload --port 8000
```
- **Customer Website**: `http://127.0.0.1:8000`
- **Admin Login**: `http://127.0.0.1:8000/admin/login`
- **API Health**: `http://127.0.0.1:8000/api/health`

---

## Running Tests
```powershell
$env:DATABASE_URL="sqlite+pysqlite:///./dishcheck.db"
pytest tests/agent/test_autonomous_waiter.py -q
pytest tests/api/test_dishcheck_api.py -q
pytest tests/rag/test_rag_evaluation.py -q
```
