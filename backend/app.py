from __future__ import annotations

from contextlib import asynccontextmanager
from fastapi import APIRouter, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

from backend.auth import decode_user_from_token, extract_token_from_request
from backend.config import settings
from backend.database import Base, SessionLocal, engine, ensure_schema_extensions
from backend.routes import admin_auth, admin_dashboard, admin_menu, admin_operations, public
from backend.seed import seed_database


@asynccontextmanager
async def lifespan(_app: FastAPI):
    Base.metadata.create_all(bind=engine)
    ensure_schema_extensions(engine)
    db = SessionLocal()
    try:
        seed_database(db)
        try:
            from backend.services.rag_service import get_collection, get_embedder, sync_live_restaurant_chunks
            get_collection()
            get_embedder()
            sync_live_restaurant_chunks(db, "mr-biriyaniwala")
        except Exception as exc:
            import logging
            logging.getLogger("dishcheck.rag").warning("Startup RAG warm-up skipped: %s", exc)
    finally:
        db.close()
    yield


app = FastAPI(title=settings.PROJECT_NAME, lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# API routers (/api/v1 primary + /api alias routes for review endpoints)
app.include_router(public.router)
app.include_router(admin_auth.router)
app.include_router(admin_dashboard.router)
app.include_router(admin_menu.router)
app.include_router(admin_operations.router)

legacy_review_alias_router = APIRouter(prefix="/api", tags=["Review API Aliases"])
legacy_review_alias_router.add_api_route("/reviews", public.create_public_review, methods=["POST"])
legacy_review_alias_router.add_api_route("/reviews/dish/{dish_id}", public.get_public_dish_reviews, methods=["GET"])
legacy_review_alias_router.add_api_route("/reviews/order/{order_id}", public.get_order_reviews, methods=["GET"])
legacy_review_alias_router.add_api_route("/admin/reviews", admin_operations.list_admin_reviews, methods=["GET"])
legacy_review_alias_router.add_api_route("/admin/reviews/{review_id}/status", admin_operations.moderate_review, methods=["PATCH"])
legacy_review_alias_router.add_api_route("/admin/reviews/{review_id}", admin_operations.delete_admin_review, methods=["DELETE"])
app.include_router(legacy_review_alias_router)

# Static assets for Customer Website, Organized Public Images & Uploads
app.mount("/public", StaticFiles(directory=str(settings.BASE_DIR / "public")), name="public")
app.mount("/css", StaticFiles(directory=str(settings.BASE_DIR / "css")), name="customer-css")
app.mount("/js", StaticFiles(directory=str(settings.BASE_DIR / "js")), name="customer-js")
app.mount("/media", StaticFiles(directory=str(settings.BASE_DIR / "media")), name="customer-media")
app.mount("/uploads", StaticFiles(directory=str(settings.UPLOAD_DIR)), name="uploads")
app.mount("/admin/css", StaticFiles(directory=str(settings.BASE_DIR / "admin" / "css")), name="admin-css")
app.mount("/admin/js", StaticFiles(directory=str(settings.BASE_DIR / "admin" / "js")), name="admin-js")


@app.get("/api/health")
def health_check():
    return {"status": "ok"}


@app.get("/admin/login")
def admin_login_page(request: Request):
    token = extract_token_from_request(request)
    if token:
        db = SessionLocal()
        try:
            if decode_user_from_token(token, db):
                return RedirectResponse(url="/admin/dashboard", status_code=302)
        finally:
            db.close()
    return FileResponse(str(settings.BASE_DIR / "admin" / "login.html"))


@app.get("/admin/forgot-password")
def admin_forgot_password_page(request: Request):
    token = extract_token_from_request(request)
    if token:
        db = SessionLocal()
        try:
            if decode_user_from_token(token, db):
                return RedirectResponse(url="/admin/dashboard", status_code=302)
        finally:
            db.close()
    return FileResponse(str(settings.BASE_DIR / "admin" / "forgot-password.html"))


@app.get("/admin")
def admin_root_redirect():
    return RedirectResponse(url="/admin/dashboard", status_code=302)


@app.get("/admin/{subpath:path}")
def protected_admin_shell(subpath: str, request: Request):
    """Server-side route guard: unauthenticated visits redirect to /admin/login."""
    token = extract_token_from_request(request)
    if not token:
        return RedirectResponse(url="/admin/login", status_code=302)
    db = SessionLocal()
    try:
        user = decode_user_from_token(token, db)
        if not user:
            return RedirectResponse(url="/admin/login", status_code=302)
    finally:
        db.close()
    return FileResponse(str(settings.BASE_DIR / "admin" / "index.html"))


@app.get("/r/{slug}")
def customer_restaurant_route(slug: str):
    return FileResponse(str(settings.BASE_DIR / "index.html"))


@app.get("/menu")
@app.get("/order-confirmation/{order_id}")
@app.get("/order-tracking/{order_id}")
@app.get("/order-review/{order_id}")
def customer_spa_routes(order_id: str | None = None):
    return FileResponse(str(settings.BASE_DIR / "index.html"))


@app.get("/")
def customer_root():
    return FileResponse(str(settings.BASE_DIR / "index.html"))
