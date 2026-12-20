from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, Field, field_validator, model_validator


class LoginRequest(BaseModel):
    identifier: str = Field(..., min_length=2, max_length=160)
    password: str = Field(..., min_length=4, max_length=200)


class ForgotPasswordRequest(BaseModel):
    identifier: str = Field(..., min_length=2, max_length=160)


class ResetPasswordRequest(BaseModel):
    token: str = Field(..., min_length=10, max_length=200)
    new_password: str = Field(..., min_length=8, max_length=200)


class CategoryCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)
    slug: str | None = Field(default=None, max_length=120)
    description: str = ""
    image_url: str = ""
    sort_order: int = 0
    is_active: bool = True


class CategoryUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    description: str | None = None
    image_url: str | None = None
    sort_order: int | None = None
    is_active: bool | None = None
    is_archived: bool | None = None


class CategoryReorderRequest(BaseModel):
    ordered_ids: list[str]


class NutritionInfoInput(BaseModel):
    calories_kcal: float | None = Field(default=None, ge=0, le=10000)
    protein_g: float | None = Field(default=None, ge=0, le=1000)
    sugar_g: float | None = Field(default=None, ge=0, le=1000)
    salt_g: float | None = Field(default=None, ge=0, le=200)
    serving_size: str | None = Field(default=None, max_length=120)
    source: str | None = Field(default=None, max_length=64)
    verification_status: str | None = Field(default=None, max_length=64)


class DishCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=180)
    category_id: str = Field(..., min_length=1, max_length=64)
    short_desc: str = ""
    detailed_desc: str = ""
    price: Decimal = Field(..., gt=0, max_digits=10, decimal_places=2)
    image_url: str = "media/img/handi-dum.webp"
    hero_clip_slug: str | None = None
    is_veg: bool = True
    is_available: bool = True
    unavailable_until: datetime | None = None
    unavailable_reason: str = ""
    is_featured: bool = False
    spice_level: str = "Medium"
    prep_time: str = "~15 min"
    prep_method: str = ""
    ingredients: list[str] = Field(default_factory=list)
    allergens: list[str] = Field(default_factory=list)
    dietary_suitability: list[str] = Field(default_factory=list)
    nutrition_info: NutritionInfoInput | None = None


class DishUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=180)
    category_id: str | None = None
    short_desc: str | None = None
    detailed_desc: str | None = None
    price: Decimal | None = Field(default=None, gt=0, max_digits=10, decimal_places=2)
    image_url: str | None = None
    hero_clip_slug: str | None = None
    is_veg: bool | None = None
    is_available: bool | None = None
    unavailable_until: datetime | None = None
    unavailable_reason: str | None = None
    is_featured: bool | None = None
    is_archived: bool | None = None
    spice_level: str | None = None
    prep_time: str | None = None
    prep_method: str | None = None
    ingredients: list[str] | None = None
    allergens: list[str] | None = None
    dietary_suitability: list[str] | None = None
    nutrition_info: NutritionInfoInput | None = None


class AvailabilityPatch(BaseModel):
    is_available: bool
    unavailable_until: datetime | None = None
    unavailable_reason: str = ""


class OrderItemInput(BaseModel):
    dish_id: str = Field(..., min_length=1, max_length=100)
    quantity: int = Field(..., ge=1, le=50)


class PublicOrderCreate(BaseModel):
    restaurant_id: str | None = None
    restaurant_slug: str | None = "mr-biriyaniwala"
    customer_name: str = Field(default="Table Guest", max_length=140)
    customer_phone: str | None = Field(default=None, max_length=32)
    customer_email: str | None = Field(default=None, max_length=160)
    consent_contact: bool = False
    table_number: str = Field(default="Table", max_length=32)
    payment_method: str = Field(default="upi", pattern="^(upi|card|netbanking|cod|pay_at_table)$")
    idempotency_key: str | None = Field(default=None, max_length=100)
    items: list[OrderItemInput] = Field(..., min_length=1)


class VerifyPaymentRequest(BaseModel):
    order_id: str
    payment_method: str
    gateway_response: dict[str, Any] = Field(default_factory=dict)


class DemoPaymentProcessRequest(BaseModel):
    order_id: str = Field(..., min_length=1, max_length=64)
    payment_method: str = Field(..., pattern="^(upi|card|netbanking)$")
    simulate_outcome: str = Field(default="success", pattern="^(success|fail)$")
    failure_reason: str = Field(default="", max_length=255)
    method_label: str = Field(default="", max_length=120)


class OrderStatusUpdate(BaseModel):
    status: str = Field(..., pattern="^(pending|accepted|preparing|ready|completed|cancelled)$")
    note: str = Field(default="", max_length=255)


class PaymentRefundRequest(BaseModel):
    reason: str = Field(..., min_length=3, max_length=255)


class PublicReviewCreate(BaseModel):
    restaurant_id: str | None = None
    restaurant_slug: str | None = None
    order_id: str | None = Field(default=None, max_length=64)
    dish_id: str = Field(..., min_length=1, max_length=100)
    customer_name: str = Field(default="Guest", max_length=120)
    overall_rating: int | None = Field(default=None, ge=1, le=5)
    taste_rating: int | None = Field(default=None, ge=1, le=5)
    presentation_rating: int | None = Field(default=None, ge=1, le=5)
    portion_rating: int | None = Field(default=None, ge=1, le=5)
    value_rating: int | None = Field(default=None, ge=1, le=5)
    recommended: bool | None = None
    comment: str | None = Field(default=None, max_length=1500)
    update_existing: bool = False

    @model_validator(mode="after")
    def validate_non_empty_contribution(self) -> "PublicReviewCreate":
        has_rating = any(
            v is not None
            for v in (
                self.overall_rating,
                self.taste_rating,
                self.presentation_rating,
                self.portion_rating,
                self.value_rating,
            )
        )
        has_comment = bool((self.comment or "").strip())
        if not has_rating and not has_comment:
            raise ValueError("Please provide at least one rating or written feedback before submitting.")
        return self


class ReviewModerationUpdate(BaseModel):
    moderation_status: str = Field(..., pattern="^(pending|approved|rejected|flagged)$")
    note: str = Field(default="", max_length=255)


class InventoryCreate(BaseModel):
    ingredient_name: str = Field(..., min_length=1, max_length=160)
    quantity: Decimal = Field(..., ge=0, max_digits=10, decimal_places=2)
    unit: str = Field(default="kg", min_length=1, max_length=32)
    low_stock_threshold: Decimal = Field(default=Decimal("5.00"), ge=0, max_digits=10, decimal_places=2)
    linked_dish_id: str | None = None


class InventoryUpdate(BaseModel):
    ingredient_name: str | None = Field(default=None, min_length=1, max_length=160)
    quantity: Decimal | None = Field(default=None, ge=0, max_digits=10, decimal_places=2)
    unit: str | None = Field(default=None, min_length=1, max_length=32)
    low_stock_threshold: Decimal | None = Field(default=None, ge=0, max_digits=10, decimal_places=2)
    linked_dish_id: str | None = None


class WebsiteContentUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=160)
    name_prefix: str | None = None
    name_emphasis: str | None = None
    tagline: str | None = None
    cuisine_type: str | None = None
    atmosphere: str | None = None
    story: str | None = None
    promo_banner: str | None = None
    hero_config: dict[str, Any] | None = None
    featured_dish_ids: list[str] | None = None
    featured_categories: list[str] | None = None
    phone: str | None = None
    email: str | None = None
    address: str | None = None
    instagram: str | None = None
    instagram_url: str | None = None
    map_url: str | None = None
    hours_summary: str | None = None
    hours_detail: str | None = None
    is_open_override: bool | None = None
    clear_open_override: bool = False
    google_review_url: str | None = None
    ordering_enabled: bool | None = None
    supports_cod: bool | None = None
    tax_rate: Decimal | None = Field(default=None, ge=0, le=0.5)
    packaging_fee: Decimal | None = Field(default=None, ge=0)


class StaffCreate(BaseModel):
    username: str = Field(..., min_length=2, max_length=80)
    email: str = Field(..., min_length=4, max_length=160)
    full_name: str = Field(..., min_length=2, max_length=140)
    password: str = Field(..., min_length=8, max_length=200)
    role: str = Field(default="staff", pattern="^(super_admin|restaurant_manager|staff)$")
    permissions: list[str] | None = None

    @field_validator("username")
    @classmethod
    def clean_username(cls, v: str) -> str:
        return v.strip().lower()


class StaffUpdate(BaseModel):
    full_name: str | None = Field(default=None, min_length=2, max_length=140)
    role: str | None = Field(default=None, pattern="^(super_admin|restaurant_manager|staff)$")
    permissions: list[str] | None = None
    is_active: bool | None = None
    password: str | None = Field(default=None, min_length=8, max_length=200)


class AssistantQueryRequest(BaseModel):
    restaurant_id: str | None = None
    restaurant_slug: str | None = None
    restaurant_name: str | None = None
    selected_dish: dict[str, Any] | None = None
    question: str = Field(..., min_length=1, max_length=600)
    language: str | None = Field(default=None, max_length=12)
    conversation_history: list[dict[str, Any]] = Field(default_factory=list)
