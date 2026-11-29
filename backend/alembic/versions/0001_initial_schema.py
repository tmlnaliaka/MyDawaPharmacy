"""Initial schema including clinical uploads, consultations, and inquiries

Revision ID: 0001_initial_schema
Revises:
Create Date: 2026-11-29 23:45:00.000000
"""
from typing import Sequence, Union
from alembic import op
from sqlalchemy import inspect
import sqlalchemy as sa

from app.db.base import Base
import app.models.models  # noqa: F401

revision: str = "0001_initial_schema"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    Base.metadata.create_all(bind=bind)

    # Ensure new columns exist on pre-existing consultations tables (e.g. SQLite upgrades)
    inspector = inspect(bind)
    if "consultations" in inspector.get_table_names():
        existing = {c["name"] for c in inspector.get_columns("consultations")}
        if "consultation_type" not in existing:
            op.add_column("consultations", sa.Column("consultation_type", sa.String(50), server_default="general"))
        if "preferred_date" not in existing:
            op.add_column("consultations", sa.Column("preferred_date", sa.String(20), nullable=True))
        if "preferred_time" not in existing:
            op.add_column("consultations", sa.Column("preferred_time", sa.String(20), nullable=True))
        if "mode" not in existing:
            op.add_column("consultations", sa.Column("mode", sa.String(20), server_default="video"))
        if "attachment_paths" not in existing:
            op.add_column("consultations", sa.Column("attachment_paths", sa.JSON(), nullable=True))


def downgrade() -> None:
    bind = op.get_bind()
    Base.metadata.drop_all(bind=bind)
