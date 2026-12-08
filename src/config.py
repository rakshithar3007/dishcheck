"""Application configuration loaded from environment variables."""

from dataclasses import dataclass
from pathlib import Path
import os

from dotenv import load_dotenv

load_dotenv()

BASE_DIR = Path(__file__).resolve().parent.parent


@dataclass(frozen=True)
class Settings:
    """Central configuration for DishCheck AI."""

    groq_api_key: str = os.getenv("GROQ_API_KEY", "")
    groq_model: str = os.getenv("GROQ_MODEL", "openai/gpt-oss-20b")
    groq_temperature: float = float(os.getenv("GROQ_TEMPERATURE", "0.2"))
    groq_max_tokens: int = int(os.getenv("GROQ_MAX_TOKENS", "500"))
    chroma_persist_dir: Path = Path(
        os.getenv("CHROMA_PERSIST_DIR", str(BASE_DIR / "data" / "chroma"))
    )
    chroma_collection_name: str = os.getenv(
        "CHROMA_COLLECTION_NAME", "dishcheck_reviews"
    )
    embedding_model: str = os.getenv("EMBEDDING_MODEL", "BAAI/bge-small-en-v1.5")
    dataset_dir: Path = Path(
        os.getenv("DATASET_DIR", str(BASE_DIR / "data" / "DishCheck_AI_Dataset"))
    )


settings = Settings()
