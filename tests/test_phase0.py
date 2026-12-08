"""Phase 0 setup verification tests."""

import importlib.util
from fastapi.testclient import TestClient

from src.api.main import app
from src.config import settings


def test_health_endpoint() -> None:
    """FastAPI skeleton /health endpoint returns HTTP 200."""
    client = TestClient(app)
    response = client.get("/health")
    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "ok"
    assert payload["embedding_model"] == settings.embedding_model


def test_no_heavy_ml_frameworks_installed() -> None:
    """Verify PyTorch and sentence-transformers are excluded for 512 MB RAM budget."""
    assert importlib.util.find_spec("torch") is None
    assert importlib.util.find_spec("sentence_transformers") is None


def test_dataset_dir_exists() -> None:
    """Verify configured dataset directory exists."""
    assert settings.dataset_dir.exists()
