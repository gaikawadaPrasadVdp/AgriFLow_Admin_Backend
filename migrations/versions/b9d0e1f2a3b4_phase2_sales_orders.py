"""phase2_sales_orders

Revision ID: b9d0e1f2a3b4
Revises: a8c9d0e1f2a3
Create Date: 2026-12-07 16:50:00.000000
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "b9d0e1f2a3b4"
down_revision: Union[str, None] = "a8c9d0e1f2a3"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("CREATE SEQUENCE IF NOT EXISTS sales_order_seq START 1")

    op.create_table(
        "sales_orders",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("order_number", sa.String(40), nullable=False),
        sa.Column(
            "batch_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("warehouse_batches.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "warehouse_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("warehouses.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("grain_type", sa.String(80), nullable=False),
        sa.Column("quality_grade", sa.String(10), nullable=False),
        sa.Column("buyer_name", sa.String(160), nullable=False),
        sa.Column("buyer_contact", sa.String(40), nullable=True),
        sa.Column("quantity_kg", sa.Numeric(14, 2), nullable=False),
        sa.Column("selling_price_per_kg", sa.Numeric(14, 2), nullable=False),
        sa.Column("procurement_cost_per_kg", sa.Numeric(14, 2), nullable=False, server_default="0"),
        sa.Column("total_revenue", sa.Numeric(15, 2), nullable=False),
        sa.Column("total_cost", sa.Numeric(15, 2), nullable=False),
        sa.Column("gross_profit", sa.Numeric(15, 2), nullable=False),
        sa.Column("status", sa.String(20), nullable=False, server_default="confirmed"),
        sa.Column("sale_date", sa.Date(), nullable=False),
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
    op.create_index("ix_sales_orders_order_number", "sales_orders", ["order_number"], unique=True)
    op.create_index("ix_sales_orders_batch_id", "sales_orders", ["batch_id"])
    op.create_index("ix_sales_orders_warehouse_id", "sales_orders", ["warehouse_id"])
    op.create_index("ix_sales_orders_sale_date", "sales_orders", ["sale_date"])
    op.create_index("ix_sales_orders_status_date", "sales_orders", ["status", "sale_date"])
    op.create_index("ix_sales_orders_grain_grade", "sales_orders", ["grain_type", "quality_grade"])


def downgrade() -> None:
    op.drop_index("ix_sales_orders_grain_grade", table_name="sales_orders")
    op.drop_index("ix_sales_orders_status_date", table_name="sales_orders")
    op.drop_index("ix_sales_orders_sale_date", table_name="sales_orders")
    op.drop_index("ix_sales_orders_warehouse_id", table_name="sales_orders")
    op.drop_index("ix_sales_orders_batch_id", table_name="sales_orders")
    op.drop_index("ix_sales_orders_order_number", table_name="sales_orders")
    op.drop_table("sales_orders")
    op.execute("DROP SEQUENCE IF EXISTS sales_order_seq")
