from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
import uuid

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.database import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def gen_uuid() -> str:
    return str(uuid.uuid4())


class Restaurant(Base):
    __tablename__ = "restaurants"

    id: Mapped[str] = mapped_column(String(80), primary_key=True)
    slug: Mapped[str] = mapped_column(String(80), unique=True, nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    name_prefix: Mapped[str] = mapped_column(String(80), default="", nullable=False)
    name_emphasis: Mapped[str] = mapped_column(String(120), default="", nullable=False)
    tagline: Mapped[str] = mapped_column(String(255), default="", nullable=False)
    cuisine_type: Mapped[str] = mapped_column(String(255), default="", nullable=False)
    atmosphere: Mapped[str] = mapped_column(Text, default="", nullable=False)
    story: Mapped[str] = mapped_column(Text, default="", nullable=False)
    currency_symbol: Mapped[str] = mapped_column(String(8), default="₹", nullable=False)
    ordering_enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    tax_rate: Mapped[Decimal] = mapped_column(Numeric(5, 4), default=Decimal("0.0500"), nullable=False)
    packaging_fee: Mapped[Decimal] = mapped_column(Numeric(10, 2), default=Decimal("0.00"), nullable=False)
    supports_cod: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    is_open_override: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    google_review_url: Mapped[str | None] = mapped_column(String(500), nullable=True)

    city: Mapped[str] = mapped_column(String(100), default="", nullable=False)
    neighborhood: Mapped[str] = mapped_column(String(120), default="", nullable=False)
    timezone_name: Mapped[str] = mapped_column(String(64), default="Asia/Kolkata", nullable=False)
    address: Mapped[str] = mapped_column(Text, default="", nullable=False)
    phone: Mapped[str] = mapped_column(String(40), default="", nullable=False)
    phone_href: Mapped[str] = mapped_column(String(60), default="", nullable=False)
    email: Mapped[str] = mapped_column(String(160), default="", nullable=False)
    instagram: Mapped[str] = mapped_column(String(120), default="", nullable=False)
    instagram_url: Mapped[str] = mapped_column(String(300), default="", nullable=False)
    map_url: Mapped[str] = mapped_column(String(500), default="", nullable=False)
    hours_summary: Mapped[str] = mapped_column(String(160), default="", nullable=False)
    hours_detail: Mapped[str] = mapped_column(String(255), default="", nullable=False)

    schedule: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    theme: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    hero_config: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    media_config: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    promo_banner: Mapped[str] = mapped_column(String(280), default="", nullable=False)
    featured_categories: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    categories: Mapped[list[Category]] = relationship(back_populates="restaurant", cascade="all, delete-orphan")
    dishes: Mapped[list[Dish]] = relationship(back_populates="restaurant", cascade="all, delete-orphan")
    orders: Mapped[list[Order]] = relationship(back_populates="restaurant")
    reviews: Mapped[list[DishReview]] = relationship(back_populates="restaurant")
    inventory_items: Mapped[list[InventoryItem]] = relationship(back_populates="restaurant")


class Category(Base):
    __tablename__ = "categories"
    __table_args__ = (UniqueConstraint("restaurant_id", "slug", name="uq_category_restaurant_slug"),)

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=gen_uuid)
    restaurant_id: Mapped[str] = mapped_column(ForeignKey("restaurants.id", ondelete="CASCADE"), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    slug: Mapped[str] = mapped_column(String(120), nullable=False)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    image_url: Mapped[str] = mapped_column(String(400), default="", nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    is_archived: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    restaurant: Mapped[Restaurant] = relationship(back_populates="categories")
    dishes: Mapped[list[Dish]] = relationship(back_populates="category_obj")


class Dish(Base):
    __tablename__ = "dishes"

    id: Mapped[str] = mapped_column(String(100), primary_key=True, default=gen_uuid)
    restaurant_id: Mapped[str] = mapped_column(ForeignKey("restaurants.id", ondelete="CASCADE"), nullable=False, index=True)
    category_id: Mapped[str] = mapped_column(ForeignKey("categories.id", ondelete="RESTRICT"), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(180), nullable=False)
    short_desc: Mapped[str] = mapped_column(Text, default="", nullable=False)
    detailed_desc: Mapped[str] = mapped_column(Text, default="", nullable=False)
    price: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    image_url: Mapped[str] = mapped_column(String(500), default="media/img/handi-dum.webp", nullable=False)
    hero_clip_slug: Mapped[str | None] = mapped_column(String(80), nullable=True)

    is_veg: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    dietary_classification: Mapped[str] = mapped_column(String(32), default="unknown", nullable=False)
    is_available: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    unavailable_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    unavailable_reason: Mapped[str] = mapped_column(String(200), default="", nullable=False)
    is_featured: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    is_archived: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    spice_level: Mapped[str] = mapped_column(String(40), default="Medium", nullable=False)
    prep_time: Mapped[str] = mapped_column(String(120), default="~15 min", nullable=False)
    prep_method: Mapped[str] = mapped_column(String(200), default="", nullable=False)
    ingredients: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    allergens: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    dietary_suitability: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    knowledge_meta: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    restaurant: Mapped[Restaurant] = relationship(back_populates="dishes")
    category_obj: Mapped[Category] = relationship(back_populates="dishes")
    reviews: Mapped[list[DishReview]] = relationship(back_populates="dish")


class Customer(Base):
    __tablename__ = "customers"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=gen_uuid)
    restaurant_id: Mapped[str] = mapped_column(ForeignKey("restaurants.id", ondelete="CASCADE"), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(140), default="Table Guest", nullable=False)
    phone: Mapped[str | None] = mapped_column(String(32), nullable=True, index=True)
    email: Mapped[str | None] = mapped_column(String(160), nullable=True)
    consent_contact: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    orders: Mapped[list[Order]] = relationship(back_populates="customer")
    reviews: Mapped[list[DishReview]] = relationship(back_populates="customer")


class Order(Base):
    __tablename__ = "orders"

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    restaurant_id: Mapped[str] = mapped_column(ForeignKey("restaurants.id", ondelete="CASCADE"), nullable=False, index=True)
    customer_id: Mapped[str | None] = mapped_column(ForeignKey("customers.id", ondelete="SET NULL"), nullable=True, index=True)
    customer_name: Mapped[str] = mapped_column(String(140), default="Table Guest", nullable=False)
    table_number: Mapped[str] = mapped_column(String(32), default="Table", nullable=False)

    subtotal: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    tax_amount: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    packaging_fee: Mapped[Decimal] = mapped_column(Numeric(10, 2), default=Decimal("0.00"), nullable=False)
    total_amount: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)

    payment_method: Mapped[str] = mapped_column(String(32), nullable=False)
    payment_status: Mapped[str] = mapped_column(String(32), default="pending", nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="pending", nullable=False, index=True)
    status_history: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    idempotency_key: Mapped[str | None] = mapped_column(String(100), unique=True, nullable=True)
    estimated_prep_time: Mapped[str] = mapped_column(String(64), default="20–25 mins", nullable=False)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    restaurant: Mapped[Restaurant] = relationship(back_populates="orders")
    customer: Mapped[Customer | None] = relationship(back_populates="orders")
    items: Mapped[list[OrderItem]] = relationship(back_populates="order", cascade="all, delete-orphan")
    payments: Mapped[list[Payment]] = relationship(back_populates="order", cascade="all, delete-orphan")
    reviews: Mapped[list[DishReview]] = relationship(back_populates="order")


class OrderItem(Base):
    __tablename__ = "order_items"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=gen_uuid)
    order_id: Mapped[str] = mapped_column(ForeignKey("orders.id", ondelete="CASCADE"), nullable=False, index=True)
    dish_id: Mapped[str | None] = mapped_column(ForeignKey("dishes.id", ondelete="SET NULL"), nullable=True, index=True)
    dish_name_snapshot: Mapped[str] = mapped_column(String(180), nullable=False)
    unit_price_snapshot: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    line_total: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)

    order: Mapped[Order] = relationship(back_populates="items")
    dish: Mapped[Dish | None] = relationship()


class Payment(Base):
    __tablename__ = "payments"

    id: Mapped[str] = mapped_column(String(48), primary_key=True)
    order_id: Mapped[str] = mapped_column(ForeignKey("orders.id", ondelete="CASCADE"), nullable=False, index=True)
    restaurant_id: Mapped[str] = mapped_column(ForeignKey("restaurants.id", ondelete="CASCADE"), nullable=False, index=True)
    payment_method: Mapped[str] = mapped_column(String(32), nullable=False)
    payment_mode: Mapped[str] = mapped_column(String(24), default="demo", nullable=False, index=True)
    gateway_provider: Mapped[str] = mapped_column(String(48), default="razorpay", nullable=False)
    gateway_order_id: Mapped[str | None] = mapped_column(String(120), nullable=True)
    transaction_ref: Mapped[str | None] = mapped_column(String(140), nullable=True)
    amount: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="pending", nullable=False, index=True)
    verified_by_gateway: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    gateway_payload: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    refund_ref: Mapped[str | None] = mapped_column(String(140), nullable=True)
    refund_reason: Mapped[str | None] = mapped_column(String(255), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    order: Mapped[Order] = relationship(back_populates="payments")


class DishReview(Base):
    __tablename__ = "dish_reviews"
    __table_args__ = (
        UniqueConstraint("order_id", "dish_id", name="uq_dish_reviews_order_dish"),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=gen_uuid)
    restaurant_id: Mapped[str] = mapped_column(ForeignKey("restaurants.id", ondelete="CASCADE"), nullable=False, index=True)
    dish_id: Mapped[str] = mapped_column(ForeignKey("dishes.id", ondelete="CASCADE"), nullable=False, index=True)
    customer_id: Mapped[str | None] = mapped_column(ForeignKey("customers.id", ondelete="SET NULL"), nullable=True, index=True)
    order_id: Mapped[str | None] = mapped_column(ForeignKey("orders.id", ondelete="SET NULL"), nullable=True, index=True)

    customer_name: Mapped[str] = mapped_column(String(120), default="Guest", nullable=False)
    overall_rating: Mapped[int | None] = mapped_column(Integer, nullable=True, default=None)
    taste_rating: Mapped[int | None] = mapped_column(Integer, nullable=True, default=None)
    presentation_rating: Mapped[int | None] = mapped_column(Integer, nullable=True, default=None)
    portion_rating: Mapped[int | None] = mapped_column(Integer, nullable=True, default=None)
    value_rating: Mapped[int | None] = mapped_column(Integer, nullable=True, default=None)
    recommended: Mapped[bool | None] = mapped_column(Boolean, nullable=True, default=None)
    comment: Mapped[str | None] = mapped_column(Text, nullable=True, default=None)
    photo_url: Mapped[str | None] = mapped_column(String(500), nullable=True)

    moderation_status: Mapped[str] = mapped_column(String(24), default="pending", nullable=False, index=True)
    moderated_by: Mapped[str | None] = mapped_column(String(100), nullable=True)
    moderated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    moderation_history: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    provenance: Mapped[str] = mapped_column(String(40), default="verified_customer", nullable=False)
    extracted_aspects: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    restaurant: Mapped[Restaurant] = relationship(back_populates="reviews")
    dish: Mapped[Dish] = relationship(back_populates="reviews")
    customer: Mapped[Customer | None] = relationship(back_populates="reviews")
    order: Mapped[Order | None] = relationship(back_populates="reviews")


class InventoryItem(Base):
    __tablename__ = "inventory_items"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=gen_uuid)
    restaurant_id: Mapped[str] = mapped_column(ForeignKey("restaurants.id", ondelete="CASCADE"), nullable=False, index=True)
    ingredient_name: Mapped[str] = mapped_column(String(160), nullable=False)
    quantity: Mapped[Decimal] = mapped_column(Numeric(10, 2), default=Decimal("0.00"), nullable=False)
    unit: Mapped[str] = mapped_column(String(32), default="kg", nullable=False)
    low_stock_threshold: Mapped[Decimal] = mapped_column(Numeric(10, 2), default=Decimal("5.00"), nullable=False)
    linked_dish_id: Mapped[str | None] = mapped_column(ForeignKey("dishes.id", ondelete="SET NULL"), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    restaurant: Mapped[Restaurant] = relationship(back_populates="inventory_items")
    linked_dish: Mapped[Dish | None] = relationship()


class AdminUser(Base):
    __tablename__ = "admin_users"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=gen_uuid)
    restaurant_id: Mapped[str] = mapped_column(ForeignKey("restaurants.id", ondelete="CASCADE"), nullable=False, index=True)
    username: Mapped[str] = mapped_column(String(80), unique=True, nullable=False, index=True)
    email: Mapped[str] = mapped_column(String(160), unique=True, nullable=False, index=True)
    full_name: Mapped[str] = mapped_column(String(140), nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[str] = mapped_column(String(32), default="staff", nullable=False)
    permissions: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    reset_token_hash: Mapped[str | None] = mapped_column(String(128), nullable=True)
    reset_token_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=gen_uuid)
    restaurant_id: Mapped[str] = mapped_column(ForeignKey("restaurants.id", ondelete="CASCADE"), nullable=False, index=True)
    admin_user_id: Mapped[str | None] = mapped_column(ForeignKey("admin_users.id", ondelete="SET NULL"), nullable=True)
    admin_username: Mapped[str] = mapped_column(String(100), nullable=False)
    action: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    target_type: Mapped[str] = mapped_column(String(60), nullable=False)
    target_id: Mapped[str] = mapped_column(String(100), nullable=False)
    details: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)


class SmartDiningSession(Base):
    """Persistent Smart Dining Mode session state scoped to a single restaurant."""

    __tablename__ = "smart_dining_sessions"

    id: Mapped[str] = mapped_column(String(80), primary_key=True, default=gen_uuid)
    restaurant_id: Mapped[str] = mapped_column(ForeignKey("restaurants.id", ondelete="CASCADE"), nullable=False, index=True)
    stage: Mapped[str] = mapped_column(String(40), default="greeting", nullable=False)
    channel: Mapped[str] = mapped_column(String(20), default="text", nullable=False)
    language_code: Mapped[str] = mapped_column(String(12), default="en", nullable=False)
    pending_question_key: Mapped[str | None] = mapped_column(String(40), nullable=True)
    preferences: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    skipped_questions: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    conversation_history: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    last_recommendations: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    cart_items: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    proposed_meal: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    pending_confirmation: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    confirmed_order_ids: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class DishEvidence(Base):
    """Structured per-dish knowledge base evidence document stored in PostgreSQL/SQLite."""

    __tablename__ = "dish_evidence"
    __table_args__ = {"extend_existing": True}

    id: Mapped[str] = mapped_column(String(140), primary_key=True)
    restaurant_id: Mapped[str] = mapped_column(ForeignKey("restaurants.id", ondelete="CASCADE"), nullable=False, index=True)
    dish_id: Mapped[str] = mapped_column(ForeignKey("dishes.id", ondelete="CASCADE"), nullable=False, index=True)
    dish_name: Mapped[str] = mapped_column(String(180), nullable=False)
    evidence_category: Mapped[str] = mapped_column(String(48), nullable=False, index=True)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    source_type: Mapped[str] = mapped_column(String(40), default="synthetic_demonstration", nullable=False)
    source_reference: Mapped[str] = mapped_column(String(240), default="dishcheck_catalog", nullable=False)
    verification_status: Mapped[str] = mapped_column(String(40), default="synthetic_demonstration", nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class DishTranslation(Base):
    """Scalable multilingual dish metadata preserving original dish identity and verification status."""

    __tablename__ = "dish_translations"
    __table_args__ = (
        UniqueConstraint("dish_id", "language_code", name="uq_dish_translations_dish_lang"),
        {"extend_existing": True},
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=gen_uuid)
    dish_id: Mapped[str] = mapped_column(ForeignKey("dishes.id", ondelete="CASCADE"), nullable=False, index=True)
    restaurant_id: Mapped[str] = mapped_column(ForeignKey("restaurants.id", ondelete="CASCADE"), nullable=False, index=True)
    language_code: Mapped[str] = mapped_column(String(12), nullable=False, index=True)
    translated_name: Mapped[str] = mapped_column(String(180), nullable=False)
    translated_description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    translated_ingredients: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    translated_allergens: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    translation_status: Mapped[str] = mapped_column(String(32), default="untranslated", nullable=False)
    verification_status: Mapped[str] = mapped_column(String(40), default="unverified", nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)
