"""add_crop_id_to_booking_slots

Revision ID: f2a3b4c5d6e7
Revises: e1f2a3b4c5d6
Create Date: 2026-12-03 16:25:00.000000
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "f2a3b4c5d6e7"
down_revision: Union[str, None] = "e1f2a3b4c5d6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "booking_slots",
        sa.Column("crop_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("crops.id"), nullable=True),
    )
    op.create_index("ix_booking_slots_crop_id", "booking_slots", ["crop_id"])


def downgrade() -> None:
    op.drop_index("ix_booking_slots_crop_id", table_name="booking_slots")
    op.drop_column("booking_slots", "crop_id")
