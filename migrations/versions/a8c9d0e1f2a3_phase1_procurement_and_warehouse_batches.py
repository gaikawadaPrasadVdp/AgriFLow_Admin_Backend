"""phase1_procurement_and_warehouse_batches

Revision ID: a8c9d0e1f2a3
Revises: 457d3c1c74c0
Create Date: 2026-12-07 16:35:00.000000
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "a8c9d0e1f2a3"
down_revision: Union[str, None] = "457d3c1c74c0"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("CREATE SEQUENCE IF NOT EXISTS proc_receipt_seq START 1")
    op.execute("CREATE SEQUENCE IF NOT EXISTS warehouse_batch_seq START 1")

    op.add_column("grain_sales", sa.Column("moisture_percentage", sa.Numeric(5, 2), nullable=True))
    op.add_column("grain_sales", sa.Column("receipt_number", sa.String(40), nullable=True))
    op.create_index("ix_grain_sales_receipt_number", "grain_sales", ["receipt_number"], unique=True)

    op.add_column("crop_inspections", sa.Column("moisture_percentage", sa.Numeric(5, 2), nullable=True))

    op.create_table(
        "warehouse_batches",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("batch_number", sa.String(40), nullable=False),
        sa.Column(
            "warehouse_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("warehouses.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "grain_sale_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("grain_sales.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("grain_type", sa.String(80), nullable=False),
        sa.Column("quality_grade", sa.String(10), nullable=False, server_default="A"),
        sa.Column("initial_quantity_kg", sa.Numeric(14, 2), nullable=False),
        sa.Column("quantity_kg", sa.Numeric(14, 2), nullable=False),
        sa.Column("storage_location", sa.String(50), nullable=True),
        sa.Column("inbound_date", sa.Date(), nullable=False),
        sa.Column("unit_cost", sa.Numeric(14, 2), nullable=False, server_default="0"),
        sa.Column("valuation", sa.Numeric(15, 2), nullable=False, server_default="0"),
        sa.Column("low_stock_threshold_kg", sa.Numeric(14, 2), nullable=False, server_default="100"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_warehouse_batches_batch_number", "warehouse_batches", ["batch_number"], unique=True)
    op.create_index("ix_warehouse_batches_warehouse_id", "warehouse_batches", ["warehouse_id"])
    op.create_index("ix_warehouse_batches_grain_sale_id", "warehouse_batches", ["grain_sale_id"])
    op.create_index("ix_warehouse_batches_grain_type", "warehouse_batches", ["grain_type"])
    op.create_index("ix_warehouse_batches_wh_grain", "warehouse_batches", ["warehouse_id", "grain_type"])
    op.create_index("ix_warehouse_batches_inbound_date", "warehouse_batches", ["inbound_date"])

    op.create_table(
        "stock_movements",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "batch_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("warehouse_batches.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "warehouse_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("warehouses.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("movement_type", sa.String(20), nullable=False),
        sa.Column("quantity_kg", sa.Numeric(14, 2), nullable=False),
        sa.Column("balance_after_kg", sa.Numeric(14, 2), nullable=False),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column("reference_type", sa.String(60), nullable=True),
        sa.Column("reference_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "actor_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_stock_movements_batch_id", "stock_movements", ["batch_id"])
    op.create_index("ix_stock_movements_warehouse_id", "stock_movements", ["warehouse_id"])
    op.create_index("ix_stock_movements_batch_created", "stock_movements", ["batch_id", "created_at"])
    op.create_index("ix_stock_movements_wh_created", "stock_movements", ["warehouse_id", "created_at"])


def downgrade() -> None:
    op.drop_index("ix_stock_movements_wh_created", table_name="stock_movements")
    op.drop_index("ix_stock_movements_batch_created", table_name="stock_movements")
    op.drop_index("ix_stock_movements_warehouse_id", table_name="stock_movements")
    op.drop_index("ix_stock_movements_batch_id", table_name="stock_movements")
    op.drop_table("stock_movements")

    op.drop_index("ix_warehouse_batches_inbound_date", table_name="warehouse_batches")
    op.drop_index("ix_warehouse_batches_wh_grain", table_name="warehouse_batches")
    op.drop_index("ix_warehouse_batches_grain_type", table_name="warehouse_batches")
    op.drop_index("ix_warehouse_batches_grain_sale_id", table_name="warehouse_batches")
    op.drop_index("ix_warehouse_batches_warehouse_id", table_name="warehouse_batches")
    op.drop_index("ix_warehouse_batches_batch_number", table_name="warehouse_batches")
    op.drop_table("warehouse_batches")

    op.drop_column("crop_inspections", "moisture_percentage")
    op.drop_index("ix_grain_sales_receipt_number", table_name="grain_sales")
    op.drop_column("grain_sales", "receipt_number")
    op.drop_column("grain_sales", "moisture_percentage")

    op.execute("DROP SEQUENCE IF EXISTS warehouse_batch_seq")
    op.execute("DROP SEQUENCE IF EXISTS proc_receipt_seq")
