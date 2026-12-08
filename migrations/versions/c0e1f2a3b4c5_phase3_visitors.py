"""phase3_visitors

Revision ID: c0e1f2a3b4c5
Revises: b9d0e1f2a3b4
Create Date: 2026-12-07 16:55:00.000000
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "c0e1f2a3b4c5"
down_revision: Union[str, None] = "b9d0e1f2a3b4"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "visitors",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("visitor_name", sa.String(160), nullable=False),
        sa.Column("contact_number", sa.String(20), nullable=False),
        sa.Column("purpose", sa.String(40), nullable=False, server_default="other"),
        sa.Column("visit_datetime", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "assigned_manager_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "warehouse_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("warehouses.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("status", sa.String(20), nullable=False, server_default="scheduled"),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column(
            "created_by",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_visitors_visit_datetime", "visitors", ["visit_datetime"])
    op.create_index("ix_visitors_status_dt", "visitors", ["status", "visit_datetime"])
    op.create_index("ix_visitors_assigned_manager_id", "visitors", ["assigned_manager_id"])
    op.create_index("ix_visitors_warehouse_id", "visitors", ["warehouse_id"])


def downgrade() -> None:
    op.drop_index("ix_visitors_warehouse_id", table_name="visitors")
    op.drop_index("ix_visitors_assigned_manager_id", table_name="visitors")
    op.drop_index("ix_visitors_status_dt", table_name="visitors")
    op.drop_index("ix_visitors_visit_datetime", table_name="visitors")
    op.drop_table("visitors")
