from __future__ import annotations

from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from backend.config import settings


def build_engine(database_url: str | None = None):
    """Create a SQLAlchemy engine configured for PostgreSQL (or explicit test DSN)."""
    dsn = (database_url or settings.DATABASE_URL).strip()
    if dsn.startswith("postgres://"):
        dsn = "postgresql+psycopg2://" + dsn[len("postgres://"):]
    elif dsn.startswith("postgresql://"):
        dsn = "postgresql+psycopg2://" + dsn[len("postgresql://"):]

    connect_args = {}
    if dsn.startswith("sqlite"):
        connect_args["check_same_thread"] = False
    elif "render.com" in dsn and "sslmode=" not in dsn:
        connect_args["sslmode"] = "require"

    return create_engine(
        dsn,
        connect_args=connect_args,
        pool_pre_ping=True,
        future=True,
    )


engine = build_engine()
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine, future=True)


class Base(DeclarativeBase):
    pass


def get_db():
    """Yield a transactional SQLAlchemy session with automatic rollback on exception."""
    db = SessionLocal()
    try:
        yield db
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def ensure_schema_extensions(target_engine=None) -> None:
    """Safely add additive columns and nullable review constraints on existing SQLite/PostgreSQL databases."""
    eng = target_engine or engine
    inspector = inspect(eng)
    table_names = set(inspector.get_table_names())
    dialect = eng.dialect.name

    if "dishes" in table_names:
        dish_cols = {c["name"] for c in inspector.get_columns("dishes")}
        with eng.begin() as conn:
            if "dietary_classification" not in dish_cols:
                conn.execute(text("ALTER TABLE dishes ADD COLUMN dietary_classification VARCHAR(32) NOT NULL DEFAULT 'unknown'"))
                conn.execute(text("UPDATE dishes SET dietary_classification = CASE WHEN is_veg THEN 'vegetarian' ELSE 'non_vegetarian' END WHERE dietary_classification = 'unknown'"))
            if "knowledge_meta" not in dish_cols:
                col_type = "JSON" if dialect == "postgresql" else "TEXT"
                default_val = "'{}'"
                conn.execute(text(f"ALTER TABLE dishes ADD COLUMN knowledge_meta {col_type} NOT NULL DEFAULT {default_val}"))

    if "smart_dining_sessions" in table_names:
        sd_cols = {c["name"] for c in inspector.get_columns("smart_dining_sessions")}
        json_type = "JSON" if dialect == "postgresql" else "TEXT"
        bool_default = "FALSE" if dialect == "postgresql" else "0"
        with eng.begin() as conn:
            if "cart_items" not in sd_cols:
                conn.execute(text(f"ALTER TABLE smart_dining_sessions ADD COLUMN cart_items {json_type} NOT NULL DEFAULT '[]'"))
            if "proposed_meal" not in sd_cols:
                conn.execute(text(f"ALTER TABLE smart_dining_sessions ADD COLUMN proposed_meal {json_type}"))
            if "pending_confirmation" not in sd_cols:
                conn.execute(text(f"ALTER TABLE smart_dining_sessions ADD COLUMN pending_confirmation BOOLEAN NOT NULL DEFAULT {bool_default}"))
            if "confirmed_order_ids" not in sd_cols:
                conn.execute(text(f"ALTER TABLE smart_dining_sessions ADD COLUMN confirmed_order_ids {json_type} NOT NULL DEFAULT '[]'"))
            if "language_code" not in sd_cols:
                conn.execute(text("ALTER TABLE smart_dining_sessions ADD COLUMN language_code VARCHAR(12) NOT NULL DEFAULT 'en'"))

    if "payments" in table_names:
        cols = {c["name"] for c in inspector.get_columns("payments")}
        if "payment_mode" not in cols:
            with eng.begin() as conn:
                conn.execute(text("ALTER TABLE payments ADD COLUMN payment_mode VARCHAR(24) NOT NULL DEFAULT 'razorpay'"))

    if "orders" in table_names:
        order_cols = {c["name"] for c in inspector.get_columns("orders")}
        with eng.begin() as conn:
            if "table_id" not in order_cols:
                conn.execute(text("ALTER TABLE orders ADD COLUMN table_id VARCHAR(64)"))
            if "dining_session_id" not in order_cols:
                conn.execute(text("ALTER TABLE orders ADD COLUMN dining_session_id VARCHAR(64)"))
            if "reservation_id" not in order_cols:
                conn.execute(text("ALTER TABLE orders ADD COLUMN reservation_id VARCHAR(64)"))
            if "order_source" not in order_cols:
                conn.execute(text("ALTER TABLE orders ADD COLUMN order_source VARCHAR(32) NOT NULL DEFAULT 'customer_website'"))

    if "dish_reviews" in table_names:
        rev_cols = {c["name"]: c for c in inspector.get_columns("dish_reviews")}
        with eng.begin() as conn:
            if "moderated_by" not in rev_cols:
                conn.execute(text("ALTER TABLE dish_reviews ADD COLUMN moderated_by VARCHAR(100)"))
            if "moderated_at" not in rev_cols:
                col_type = "TIMESTAMP WITH TIME ZONE" if dialect == "postgresql" else "DATETIME"
                conn.execute(text(f"ALTER TABLE dish_reviews ADD COLUMN moderated_at {col_type}"))
            if "provenance" not in rev_cols:
                conn.execute(text("ALTER TABLE dish_reviews ADD COLUMN provenance VARCHAR(40) NOT NULL DEFAULT 'verified_customer'"))
            if "extracted_aspects" not in rev_cols:
                col_type = "JSON" if dialect == "postgresql" else "TEXT"
                conn.execute(text(f"ALTER TABLE dish_reviews ADD COLUMN extracted_aspects {col_type} NOT NULL DEFAULT '{{}}'"))

            if dialect == "postgresql":
                for col_name in (
                    "overall_rating",
                    "taste_rating",
                    "presentation_rating",
                    "portion_rating",
                    "value_rating",
                    "recommended",
                    "comment",
                ):
                    if col_name in rev_cols and not rev_cols[col_name].get("nullable", True):
                        conn.execute(text(f"ALTER TABLE dish_reviews ALTER COLUMN {col_name} DROP NOT NULL"))
                        conn.execute(text(f"ALTER TABLE dish_reviews ALTER COLUMN {col_name} DROP DEFAULT"))
                conn.execute(
                    text(
                        "CREATE UNIQUE INDEX IF NOT EXISTS uq_dish_reviews_order_dish "
                        "ON dish_reviews (order_id, dish_id)"
                    )
                )
                conn.execute(text("CREATE INDEX IF NOT EXISTS ix_dish_reviews_order_id ON dish_reviews (order_id)"))
            elif dialect == "sqlite":
                needs_rebuild = any(
                    not rev_cols.get(c, {}).get("nullable", True)
                    for c in ("overall_rating", "taste_rating", "presentation_rating", "portion_rating", "value_rating", "comment")
                )
                if needs_rebuild:
                    conn.execute(text("PRAGMA foreign_keys=OFF"))
                    conn.execute(
                        text(
                            """
                            CREATE TABLE dish_reviews_new (
                                id VARCHAR(64) NOT NULL PRIMARY KEY,
                                restaurant_id VARCHAR(80) NOT NULL REFERENCES restaurants(id) ON DELETE CASCADE,
                                dish_id VARCHAR(100) NOT NULL REFERENCES dishes(id) ON DELETE CASCADE,
                                customer_id VARCHAR(64) REFERENCES customers(id) ON DELETE SET NULL,
                                order_id VARCHAR(40) REFERENCES orders(id) ON DELETE SET NULL,
                                customer_name VARCHAR(120) NOT NULL DEFAULT 'Guest',
                                overall_rating INTEGER,
                                taste_rating INTEGER,
                                presentation_rating INTEGER,
                                portion_rating INTEGER,
                                value_rating INTEGER,
                                recommended BOOLEAN,
                                comment TEXT,
                                photo_url VARCHAR(500),
                                moderation_status VARCHAR(24) NOT NULL DEFAULT 'pending',
                                moderated_by VARCHAR(100),
                                moderated_at DATETIME,
                                moderation_history JSON NOT NULL,
                                created_at DATETIME NOT NULL,
                                updated_at DATETIME NOT NULL,
                                CONSTRAINT uq_dish_reviews_order_dish UNIQUE (order_id, dish_id)
                            )
                            """
                        )
                    )
                    conn.execute(
                        text(
                            """
                            INSERT INTO dish_reviews_new (
                                id, restaurant_id, dish_id, customer_id, order_id, customer_name,
                                overall_rating, taste_rating, presentation_rating, portion_rating, value_rating,
                                recommended, comment, photo_url, moderation_status, moderated_by, moderated_at,
                                moderation_history, created_at, updated_at
                            )
                            SELECT
                                id, restaurant_id, dish_id, customer_id, order_id, customer_name,
                                overall_rating, taste_rating, presentation_rating, portion_rating, value_rating,
                                recommended, comment, photo_url, moderation_status, moderated_by, moderated_at,
                                moderation_history, created_at, updated_at
                            FROM dish_reviews
                            """
                        )
                    )
                    conn.execute(text("DROP TABLE dish_reviews"))
                    conn.execute(text("ALTER TABLE dish_reviews_new RENAME TO dish_reviews"))
                    conn.execute(text("CREATE INDEX IF NOT EXISTS ix_dish_reviews_restaurant_id ON dish_reviews (restaurant_id)"))
                    conn.execute(text("CREATE INDEX IF NOT EXISTS ix_dish_reviews_dish_id ON dish_reviews (dish_id)"))
                    conn.execute(text("CREATE INDEX IF NOT EXISTS ix_dish_reviews_customer_id ON dish_reviews (customer_id)"))
                    conn.execute(text("CREATE INDEX IF NOT EXISTS ix_dish_reviews_order_id ON dish_reviews (order_id)"))
                    conn.execute(text("CREATE INDEX IF NOT EXISTS ix_dish_reviews_moderation_status ON dish_reviews (moderation_status)"))
                    conn.execute(text("CREATE INDEX IF NOT EXISTS ix_dish_reviews_created_at ON dish_reviews (created_at)"))
                    conn.execute(text("PRAGMA foreign_keys=ON"))
                else:
                    conn.execute(
                        text(
                            "CREATE UNIQUE INDEX IF NOT EXISTS uq_dish_reviews_order_dish "
                            "ON dish_reviews (order_id, dish_id)"
                        )
                    )
                    conn.execute(text("CREATE INDEX IF NOT EXISTS ix_dish_reviews_order_id ON dish_reviews (order_id)"))
