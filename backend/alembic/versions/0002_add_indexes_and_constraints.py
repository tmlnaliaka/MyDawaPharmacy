"""Add foreign-key and status indexes for query performance and data integrity

Revision ID: 0002_add_indexes
Revises: 0001_initial_schema
Create Date: 2026-11-30 14:00:00.000000
"""
from typing import Sequence, Union
from alembic import op
from sqlalchemy import inspect

revision: str = "0002_add_indexes"
down_revision: Union[str, None] = "0001_initial_schema"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_INDEXES = [
    ("ix_cart_items_user_id", "cart_items", ["user_id"]),
    ("ix_cart_items_product_id", "cart_items", ["product_id"]),
    ("ix_orders_user_id", "orders", ["user_id"]),
    ("ix_order_items_order_id", "order_items", ["order_id"]),
    ("ix_order_items_product_id", "order_items", ["product_id"]),
    ("ix_consultations_user_id", "consultations", ["user_id"]),
    ("ix_consultations_status", "consultations", ["status"]),
]


def upgrade() -> None:
    bind = op.get_bind()
    inspector = inspect(bind)
    tables = set(inspector.get_table_names())
    for idx_name, table_name, cols in _INDEXES:
        if table_name not in tables:
            continue
        existing = {idx["name"] for idx in inspector.get_indexes(table_name)}
        if idx_name not in existing:
            op.create_index(idx_name, table_name, cols, unique=False)


def downgrade() -> None:
    bind = op.get_bind()
    inspector = inspect(bind)
    tables = set(inspector.get_table_names())
    for idx_name, table_name, _ in reversed(_INDEXES):
        if table_name not in tables:
            continue
        existing = {idx["name"] for idx in inspector.get_indexes(table_name)}
        if idx_name in existing:
            op.drop_index(idx_name, table_name=table_name)
