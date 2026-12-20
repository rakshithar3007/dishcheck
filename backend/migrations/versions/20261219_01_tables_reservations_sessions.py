"""Add restaurant_tables, reservation_settings, reservations, reservation_items, reservation_events, dining_sessions, and order table/session links.

Revision ID: 20261219_01
Revises: 20261206_01
Create Date: 2026-12-19
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "20261219_01"
down_revision = "20261206_01"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    tables = set(inspector.get_table_names())

    if "restaurant_tables" not in tables:
        op.create_table(
            "restaurant_tables",
            sa.Column("id", sa.String(64), primary_key=True),
            sa.Column("restaurant_id", sa.String(64), sa.ForeignKey("restaurants.id", ondelete="CASCADE"), nullable=False),
            sa.Column("table_number", sa.String(24), nullable=False),
            sa.Column("capacity", sa.Integer(), nullable=False, server_default="4"),
            sa.Column("operational_status", sa.String(24), nullable=False, server_default="available"),
            sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
            sa.Column("qr_token", sa.String(96), nullable=False, unique=True),
            sa.Column("notes", sa.Text(), nullable=False, server_default=""),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
            sa.UniqueConstraint("restaurant_id", "table_number", name="uq_restaurant_tables_rest_num"),
        )
        op.create_index("ix_restaurant_tables_restaurant_id", "restaurant_tables", ["restaurant_id"])
        op.create_index("ix_restaurant_tables_qr_token", "restaurant_tables", ["qr_token"], unique=True)

    if "reservation_settings" not in tables:
        op.create_table(
            "reservation_settings",
            sa.Column("restaurant_id", sa.String(64), sa.ForeignKey("restaurants.id", ondelete="CASCADE"), primary_key=True),
            sa.Column("timezone", sa.String(64), nullable=False, server_default="Asia/Kolkata"),
            sa.Column("slot_interval_minutes", sa.Integer(), nullable=False, server_default="30"),
            sa.Column("default_duration_minutes", sa.Integer(), nullable=False, server_default="90"),
            sa.Column("min_notice_minutes", sa.Integer(), nullable=False, server_default="30"),
            sa.Column("max_advance_days", sa.Integer(), nullable=False, server_default="30"),
            sa.Column("buffer_minutes", sa.Integer(), nullable=False, server_default="15"),
            sa.Column("open_hour", sa.Integer(), nullable=False, server_default="12"),
            sa.Column("close_hour", sa.Integer(), nullable=False, server_default="23"),
            sa.Column("holidays_json", sa.JSON(), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
        )

    if "reservations" not in tables:
        op.create_table(
            "reservations",
            sa.Column("id", sa.String(64), primary_key=True),
            sa.Column("restaurant_id", sa.String(64), sa.ForeignKey("restaurants.id", ondelete="CASCADE"), nullable=False),
            sa.Column("table_id", sa.String(64), sa.ForeignKey("restaurant_tables.id", ondelete="SET NULL"), nullable=True),
            sa.Column("reference_code", sa.String(24), nullable=False, unique=True),
            sa.Column("public_token", sa.String(96), nullable=False, unique=True),
            sa.Column("customer_name", sa.String(140), nullable=False),
            sa.Column("customer_phone", sa.String(40), nullable=False),
            sa.Column("customer_email", sa.String(180), nullable=True),
            sa.Column("guest_count", sa.Integer(), nullable=False),
            sa.Column("reservation_date", sa.String(16), nullable=False),
            sa.Column("reservation_time", sa.String(8), nullable=False),
            sa.Column("duration_minutes", sa.Integer(), nullable=False, server_default="90"),
            sa.Column("start_at_utc", sa.DateTime(timezone=True), nullable=False),
            sa.Column("end_at_utc", sa.DateTime(timezone=True), nullable=False),
            sa.Column("status", sa.String(24), nullable=False, server_default="confirmed"),
            sa.Column("source", sa.String(24), nullable=False, server_default="website"),
            sa.Column("special_requests", sa.Text(), nullable=False, server_default=""),
            sa.Column("has_preorder", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("preorder_status", sa.String(24), nullable=False, server_default="none"),
            sa.Column("idempotency_key", sa.String(100), nullable=True, unique=True),
            sa.Column("created_by_admin_id", sa.String(64), sa.ForeignKey("admin_users.id", ondelete="SET NULL"), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
        )
        op.create_index("ix_reservations_restaurant_id", "reservations", ["restaurant_id"])
        op.create_index("ix_reservations_table_id", "reservations", ["table_id"])
        op.create_index("ix_reservations_date", "reservations", ["reservation_date"])
        op.create_index("ix_reservations_status", "reservations", ["status"])
        op.create_index("ix_reservations_public_token", "reservations", ["public_token"], unique=True)

    if "reservation_items" not in tables:
        op.create_table(
            "reservation_items",
            sa.Column("id", sa.String(64), primary_key=True),
            sa.Column("reservation_id", sa.String(64), sa.ForeignKey("reservations.id", ondelete="CASCADE"), nullable=False),
            sa.Column("dish_id", sa.String(64), sa.ForeignKey("dishes.id", ondelete="SET NULL"), nullable=True),
            sa.Column("dish_name_snapshot", sa.String(180), nullable=False),
            sa.Column("unit_price_snapshot", sa.Numeric(10, 2), nullable=False),
            sa.Column("quantity", sa.Integer(), nullable=False),
            sa.Column("line_total", sa.Numeric(10, 2), nullable=False),
            sa.Column("notes", sa.Text(), nullable=False, server_default=""),
        )
        op.create_index("ix_reservation_items_reservation_id", "reservation_items", ["reservation_id"])

    if "reservation_events" not in tables:
        op.create_table(
            "reservation_events",
            sa.Column("id", sa.String(64), primary_key=True),
            sa.Column("reservation_id", sa.String(64), sa.ForeignKey("reservations.id", ondelete="CASCADE"), nullable=False),
            sa.Column("event_type", sa.String(40), nullable=False),
            sa.Column("from_status", sa.String(24), nullable=True),
            sa.Column("to_status", sa.String(24), nullable=True),
            sa.Column("actor_type", sa.String(24), nullable=False, server_default="system"),
            sa.Column("actor_id", sa.String(64), nullable=True),
            sa.Column("note", sa.Text(), nullable=False, server_default=""),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=True),
        )
        op.create_index("ix_reservation_events_reservation_id", "reservation_events", ["reservation_id"])

    if "dining_sessions" not in tables:
        op.create_table(
            "dining_sessions",
            sa.Column("id", sa.String(64), primary_key=True),
            sa.Column("restaurant_id", sa.String(64), sa.ForeignKey("restaurants.id", ondelete="CASCADE"), nullable=False),
            sa.Column("table_id", sa.String(64), sa.ForeignKey("restaurant_tables.id", ondelete="CASCADE"), nullable=False),
            sa.Column("reservation_id", sa.String(64), sa.ForeignKey("reservations.id", ondelete="SET NULL"), nullable=True),
            sa.Column("customer_name", sa.String(140), nullable=False, server_default="Table Guest"),
            sa.Column("guest_count", sa.Integer(), nullable=False, server_default="2"),
            sa.Column("session_source", sa.String(24), nullable=False, server_default="walk_in"),
            sa.Column("status", sa.String(24), nullable=False, server_default="active"),
            sa.Column("session_token", sa.String(96), nullable=False, unique=True),
            sa.Column("table_pin", sa.String(12), nullable=False),
            sa.Column("checked_in_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("created_by_admin_id", sa.String(64), sa.ForeignKey("admin_users.id", ondelete="SET NULL"), nullable=True),
        )
        op.create_index("ix_dining_sessions_restaurant_id", "dining_sessions", ["restaurant_id"])
        op.create_index("ix_dining_sessions_table_id", "dining_sessions", ["table_id"])
        op.create_index("ix_dining_sessions_status", "dining_sessions", ["status"])

    if "orders" in tables:
        o_cols = {c["name"] for c in inspector.get_columns("orders")}
        with op.batch_alter_table("orders") as batch_op:
            if "table_id" not in o_cols:
                batch_op.add_column(sa.Column("table_id", sa.String(64), nullable=True))
            if "dining_session_id" not in o_cols:
                batch_op.add_column(sa.Column("dining_session_id", sa.String(64), nullable=True))
            if "reservation_id" not in o_cols:
                batch_op.add_column(sa.Column("reservation_id", sa.String(64), nullable=True))
            if "order_source" not in o_cols:
                batch_op.add_column(sa.Column("order_source", sa.String(32), nullable=False, server_default="customer_website"))


def downgrade() -> None:
    with op.batch_alter_table("orders") as batch_op:
        batch_op.drop_column("order_source")
        batch_op.drop_column("reservation_id")
        batch_op.drop_column("dining_session_id")
        batch_op.drop_column("table_id")
    op.drop_table("dining_sessions")
    op.drop_table("reservation_events")
    op.drop_table("reservation_items")
    op.drop_table("reservations")
    op.drop_table("reservation_settings")
    op.drop_table("restaurant_tables")
