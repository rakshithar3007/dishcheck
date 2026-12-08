from __future__ import annotations

import os
import secrets
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")


class Settings:
    """Central runtime configuration loaded from environment variables."""

    PROJECT_NAME: str = "DishCheck Unified API & Admin"
    BASE_DIR: Path = BASE_DIR
    UPLOAD_DIR: Path = Path(os.getenv("DISHCHECK_UPLOAD_DIR", str(BASE_DIR / "backend" / "uploads")))

    # PostgreSQL primary DSN (supports test override via DISHCHECK_DATABASE_URL / DATABASE_URL)
    DATABASE_URL: str = os.getenv(
        "DISHCHECK_DATABASE_URL",
        os.getenv("DATABASE_URL", "postgresql+psycopg2://postgres:postgres@localhost:5432/dishcheck"),
    )

    JWT_SECRET_KEY: str = os.getenv("JWT_SECRET_KEY") or secrets.token_urlsafe(48)
    JWT_ALGORITHM: str = "HS256"
    JWT_EXPIRE_MINUTES: int = int(os.getenv("JWT_EXPIRE_MINUTES", "720"))
    AUTH_COOKIE_NAME: str = "dishcheck_admin_session"
    COOKIE_SECURE: bool = os.getenv("COOKIE_SECURE", "false").lower() == "true"

    PAYMENT_MODE: str = (
        os.getenv("PAYMENT_MODE", "demo").strip().lower()
        if os.getenv("PAYMENT_MODE", "demo").strip().lower() in {"demo", "razorpay"}
        else "demo"
    )
    RAZORPAY_KEY_ID: str = os.getenv("RAZORPAY_KEY_ID", "").strip()
    RAZORPAY_KEY_SECRET: str = os.getenv("RAZORPAY_KEY_SECRET", "").strip()

    CORS_ORIGINS: list[str] = [
        o.strip()
        for o in os.getenv("CORS_ORIGINS", "http://localhost:8000,http://127.0.0.1:8000").split(",")
        if o.strip()
    ]


settings = Settings()
settings.UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
