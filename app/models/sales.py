"""Market Sales Orders (Tech Spec §5.3)."""
import uuid
from datetime import date

from sqlalchemy import Date, ForeignKey, Index, Numeric, String, Text
from sqlalchemy import Enum as SAEnum
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.models.enums import GrainGrade, SalesOrderStatus
from app.models.mixins import TimestampMixin, UUIDPKMixin


class SalesOrder(Base, UUIDPKMixin, TimestampMixin):
    """Converts warehouse batch stock into market sales with margin tracking."""

    __tablename__ = "sales_orders"
    __table_args__ = (
        Index("ix_sales_orders_sale_date", "sale_date"),
        Index("ix_sales_orders_status_date", "status", "sale_date"),
        Index("ix_sales_orders_grain_grade", "grain_type", "quality_grade"),
    )

    order_number: Mapped[str] = mapped_column(String(40), unique=True, nullable=False, index=True)
    batch_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("warehouse_batches.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    warehouse_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("warehouses.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    grain_type: Mapped[str] = mapped_column(String(80), nullable=False)
    quality_grade: Mapped[GrainGrade] = mapped_column(
        SAEnum(
            GrainGrade,
            name="sales_order_grade",
            native_enum=False,
            values_callable=lambda e: [i.value for i in e],
        ),
        nullable=False,
    )
    buyer_name: Mapped[str] = mapped_column(String(160), nullable=False)
    buyer_contact: Mapped[str | None] = mapped_column(String(40), nullable=True)
    quantity_kg: Mapped[float] = mapped_column(Numeric(14, 2), nullable=False)
    selling_price_per_kg: Mapped[float] = mapped_column(Numeric(14, 2), nullable=False)
    procurement_cost_per_kg: Mapped[float] = mapped_column(Numeric(14, 2), default=0, nullable=False)
    total_revenue: Mapped[float] = mapped_column(Numeric(15, 2), nullable=False)
    total_cost: Mapped[float] = mapped_column(Numeric(15, 2), nullable=False)
    gross_profit: Mapped[float] = mapped_column(Numeric(15, 2), nullable=False)
    status: Mapped[SalesOrderStatus] = mapped_column(
        SAEnum(
            SalesOrderStatus,
            name="sales_order_status",
            native_enum=False,
            values_callable=lambda e: [i.value for i in e],
        ),
        default=SalesOrderStatus.CONFIRMED,
        nullable=False,
    )
    sale_date: Mapped[date] = mapped_column(Date, nullable=False)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
