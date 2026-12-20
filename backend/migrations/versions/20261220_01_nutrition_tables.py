"""Add ingredient_nutrition, dish_ingredients, dish_nutrition, and nutrition_calculation_history tables.

Revision ID: 20261220_01
Revises: 20261219_01
Create Date: 2026-12-20
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "20261220_01"
down_revision = "20261219_01"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    tables = set(sa.inspect(bind).get_table_names())

    if "ingredient_nutrition" not in tables:
        op.create_table(
            "ingredient_nutrition",
            sa.Column("id", sa.String(64), primary_key=True),
            sa.Column("restaurant_id", sa.String(64), sa.ForeignKey("restaurants.id", ondelete="CASCADE"), nullable=True),
            sa.Column("name", sa.String(160), nullable=False),
            sa.Column("normalized_name", sa.String(160), nullable=False),
            sa.Column("category", sa.String(64), nullable=False, server_default="general"),
            sa.Column("standard_quantity", sa.Numeric(10, 2), nullable=False, server_default="100.00"),
            sa.Column("standard_unit", sa.String(16), nullable=False, server_default="g"),
            sa.Column("density_g_per_ml", sa.Numeric(8, 4), nullable=True),
            sa.Column("piece_weight_g", sa.Numeric(10, 2), nullable=True),
            sa.Column("tsp_g", sa.Numeric(8, 2), nullable=True),
            sa.Column("tbsp_g", sa.Numeric(8, 2), nullable=True),
            sa.Column("cup_g", sa.Numeric(8, 2), nullable=True),
            sa.Column("calories_kcal", sa.Numeric(10, 2), nullable=True),
            sa.Column("protein_g", sa.Numeric(10, 2), nullable=True),
            sa.Column("carbs_g", sa.Numeric(10, 2), nullable=True),
            sa.Column("total_fat_g", sa.Numeric(10, 2), nullable=True),
            sa.Column("saturated_fat_g", sa.Numeric(10, 2), nullable=True),
            sa.Column("total_sugar_g", sa.Numeric(10, 2), nullable=True),
            sa.Column("added_sugar_g", sa.Numeric(10, 2), nullable=True),
            sa.Column("fibre_g", sa.Numeric(10, 2), nullable=True),
            sa.Column("sodium_mg", sa.Numeric(10, 2), nullable=True),
            sa.Column("salt_g", sa.Numeric(10, 2), nullable=True),
            sa.Column("nutrition_source", sa.String(120), nullable=False, server_default="Admin Custom"),
            sa.Column("source_reference", sa.String(240), nullable=False, server_default=""),
            sa.Column("verification_status", sa.String(32), nullable=False, server_default="pending_verification"),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
        )
        op.create_index("ix_ingredient_nutrition_norm", "ingredient_nutrition", ["normalized_name"])
        op.create_index("ix_ingredient_nutrition_rest", "ingredient_nutrition", ["restaurant_id"])

    if "dish_ingredients" not in tables:
        op.create_table(
            "dish_ingredients",
            sa.Column("id", sa.String(64), primary_key=True),
            sa.Column("restaurant_id", sa.String(64), sa.ForeignKey("restaurants.id", ondelete="CASCADE"), nullable=False),
            sa.Column("dish_id", sa.String(64), sa.ForeignKey("dishes.id", ondelete="CASCADE"), nullable=False),
            sa.Column("ingredient_nutrition_id", sa.String(64), sa.ForeignKey("ingredient_nutrition.id", ondelete="SET NULL"), nullable=True),
            sa.Column("ingredient_name", sa.String(160), nullable=False),
            sa.Column("quantity", sa.Numeric(10, 3), nullable=False),
            sa.Column("unit", sa.String(24), nullable=False, server_default="g"),
            sa.Column("custom_piece_weight_g", sa.Numeric(10, 2), nullable=True),
            sa.Column("resolved_grams", sa.Numeric(10, 2), nullable=True),
            sa.Column("notes", sa.Text(), nullable=False, server_default=""),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
        )
        op.create_index("ix_dish_ingredients_dish", "dish_ingredients", ["dish_id"])
        op.create_index("ix_dish_ingredients_rest", "dish_ingredients", ["restaurant_id"])

    if "dish_nutrition" not in tables:
        op.create_table(
            "dish_nutrition",
            sa.Column("dish_id", sa.String(64), sa.ForeignKey("dishes.id", ondelete="CASCADE"), primary_key=True),
            sa.Column("restaurant_id", sa.String(64), sa.ForeignKey("restaurants.id", ondelete="CASCADE"), nullable=False),
            sa.Column("servings", sa.Numeric(6, 2), nullable=False, server_default="1.00"),
            sa.Column("serving_size_label", sa.String(80), nullable=False, server_default="1 serving"),
            sa.Column("cooked_yield_grams", sa.Numeric(10, 2), nullable=True),
            sa.Column("uses_raw_values", sa.Boolean(), nullable=False, server_default=sa.true()),
            sa.Column("calories_kcal", sa.Numeric(10, 2), nullable=True),
            sa.Column("protein_g", sa.Numeric(10, 2), nullable=True),
            sa.Column("carbs_g", sa.Numeric(10, 2), nullable=True),
            sa.Column("total_fat_g", sa.Numeric(10, 2), nullable=True),
            sa.Column("saturated_fat_g", sa.Numeric(10, 2), nullable=True),
            sa.Column("total_sugar_g", sa.Numeric(10, 2), nullable=True),
            sa.Column("added_sugar_g", sa.Numeric(10, 2), nullable=True),
            sa.Column("fibre_g", sa.Numeric(10, 2), nullable=True),
            sa.Column("sodium_mg", sa.Numeric(10, 2), nullable=True),
            sa.Column("salt_g", sa.Numeric(10, 2), nullable=True),
            sa.Column("total_recipe_json", sa.JSON(), nullable=False),
            sa.Column("completeness_status", sa.String(24), nullable=False, server_default="unavailable"),
            sa.Column("missing_ingredients", sa.JSON(), nullable=False),
            sa.Column("verification_status", sa.String(32), nullable=False, server_default="estimated"),
            sa.Column("source_version", sa.String(64), nullable=False, server_default="IFCT2017+USDA-v1"),
            sa.Column("calculated_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("verified_by_admin_id", sa.String(64), sa.ForeignKey("admin_users.id", ondelete="SET NULL"), nullable=True),
            sa.Column("verified_at", sa.DateTime(timezone=True), nullable=True),
        )
        op.create_index("ix_dish_nutrition_rest", "dish_nutrition", ["restaurant_id"])

    if "nutrition_calculation_history" not in tables:
        op.create_table(
            "nutrition_calculation_history",
            sa.Column("id", sa.String(64), primary_key=True),
            sa.Column("dish_id", sa.String(64), sa.ForeignKey("dishes.id", ondelete="CASCADE"), nullable=False),
            sa.Column("restaurant_id", sa.String(64), sa.ForeignKey("restaurants.id", ondelete="CASCADE"), nullable=False),
            sa.Column("actor_id", sa.String(64), nullable=True),
            sa.Column("action", sa.String(48), nullable=False),
            sa.Column("source_version", sa.String(64), nullable=False, server_default="IFCT2017+USDA-v1"),
            sa.Column("snapshot_json", sa.JSON(), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=True),
        )
        op.create_index("ix_nut_hist_dish", "nutrition_calculation_history", ["dish_id"])


def downgrade() -> None:
    op.drop_table("nutrition_calculation_history")
    op.drop_table("dish_nutrition")
    op.drop_table("dish_ingredients")
    op.drop_table("ingredient_nutrition")
