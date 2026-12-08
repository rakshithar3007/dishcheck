"""FastAPI application entrypoint for DishCheck AI."""

from fastapi import FastAPI

from src.config import settings

app = FastAPI(
    title="DishCheck AI",
    description="Restaurant-specific, evidence-grounded dish review assistant",
    version="0.1.0",
)


@app.get("/health")
def health_check() -> dict[str, str]:
    """Return basic service readiness status."""
    return {
        "status": "ok",
        "embedding_model": settings.embedding_model,
        "collection": settings.chroma_collection_name,
    }
