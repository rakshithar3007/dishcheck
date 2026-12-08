"""Make DishReview rating dimensions nullable, add moderation metadata & order+dish uniqueness.

Revision ID: 20261206_01
Revises:
Create Date: 2026-12-06
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "20261206_01"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    tables = set(inspector.get_table_names())

    if "payments" in tables:
        p_cols = {c["name"] for c in inspector.get_columns("payments")}
        if "payment_mode" not in p_cols:
            op.add_column("payments", sa.Column("payment_mode", sa.String(24), nullable=False, server_default="razorpay"))

    if "dish_reviews" in tables:
        r_cols = {c["name"] for c in inspector.get_columns("dish_reviews")}
        with op.batch_alter_table("dish_reviews") as batch_op:
            if "moderated_by" not in r_cols:
                batch_op.add_column(sa.Column("moderated_by", sa.String(100), nullable=True))
            if "moderated_at" not in r_cols:
                batch_op.add_column(sa.Column("moderated_at", sa.DateTime(timezone=True), nullable=True))
            for col_name in ("overall_rating", "taste_rating", "presentation_rating", "portion_rating", "value_rating"):
                batch_op.alter_column(col_name, existing_type=sa.Integer(), nullable=True)
            batch_op.alter_column("recommended", existing_type=sa.Boolean(), nullable=True)
            batch_op.alter_column("comment", existing_type=sa.Text(), nullable=True)
            existing_uqs = {u["name"] for u in inspector.get_unique_constraints("dish_reviews") if u.get("name")}
            if "uq_dish_reviews_order_dish" not in existing_uqs:
                batch_op.create_unique_constraint("uq_dish_reviews_order_dish", ["order_id", "dish_id"])
            existing_ix = {i["name"] for i in inspector.get_indexes("dish_reviews") if i.get("name")}
            if "ix_dish_reviews_order_id" not in existing_ix:
                batch_op.create_index("ix_dish_reviews_order_id", ["order_id"])


def downgrade() -> None:
    with op.batch_alter_table("dish_reviews") as batch_op:
        batch_op.drop_index("ix_dish_reviews_order_id")
        batch_op.drop_constraint("uq_dish_reviews_order_dish", type_="unique")
        batch_op.drop_column("moderated_at")
        batch_op.drop_column("moderated_by")
