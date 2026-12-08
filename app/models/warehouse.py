"""
Warehouses & Bookings (Master Plan Module 7 — the highest-concurrency-risk
module in the system; confirmed FOR UPDATE row locking in the legacy
`create_booking_slot` / `procure_grain_booking` RPCs must be preserved
exactly by the service layer that uses these models. See
app/services/booking_service.py.
"""
import uuid
from datetime import date, time

from sqlalchemy import (
    Boolean,
    Date,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    Time,
    UniqueConstraint,
)
from sqlalchemy import Enum as SAEnum
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.enums import BookingStatus, GrainGrade, StockMovementType
from app.models.mixins import CreatedAtOnlyMixin, TimestampMixin, UUIDPKMixin


class Warehouse(Base, UUIDPKMixin, CreatedAtOnlyMixin):
    __tablename__ = "warehouses"

    name: Mapped[str] = mapped_column(String(160), nullable=False)
    address: Mapped[str] = mapped_column(Text, nullable=False)
    location: Mapped[str | None] = mapped_column(String(100), nullable=True)
    contact_number: Mapped[str | None] = mapped_column(String(20), nullable=True)
    total_capacity_kg: Mapped[float] = mapped_column(Numeric(14, 2), nullable=False)
    current_load_kg: Mapped[float] = mapped_column(Numeric(14, 2), default=0, nullable=False)
    manager_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id"), nullable=True
    )
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    slots: Mapped[list["WarehouseSlot"]] = relationship(
        lazy="raise", back_populates="warehouse", cascade="all, delete-orphan", passive_deletes=True
    )
    inventory: Mapped[list["WarehouseInventory"]] = relationship(
        lazy="raise", back_populates="warehouse", cascade="all, delete-orphan", passive_deletes=True
    )


class WarehouseSlot(Base, UUIDPKMixin, CreatedAtOnlyMixin):
    """Bookable delivery time-slots per warehouse per date. Confirmed to
    exist in the live schema (referenced throughout farmer-api /
    manager-api and altered in migrations) but absent from the outdated
    base DDL — see Master Plan §1."""
    __tablename__ = "warehouse_slots"
    __table_args__ = (
        Index("ix_warehouse_slots_wh_date_status", "warehouse_id", "slot_date", "status"),
    )

    warehouse_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("warehouses.id", ondelete="CASCADE"), nullable=False, index=True
    )
    slot_date: Mapped[date] = mapped_column(Date, nullable=False)
    start_time: Mapped[time] = mapped_column(Time, nullable=False)
    end_time: Mapped[time] = mapped_column(Time, nullable=False)
    capacity_kg: Mapped[float] = mapped_column(Numeric(14, 2), nullable=False)
    booked_kg: Mapped[float] = mapped_column(Numeric(14, 2), default=0, nullable=False)
    max_bookings: Mapped[int] = mapped_column(Integer, default=10, server_default="10", nullable=False)
    current_booking_count: Mapped[int] = mapped_column(Integer, default=0, server_default="0", nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="active", nullable=False)

    warehouse: Mapped["Warehouse"] = relationship(lazy="raise", back_populates="slots")
    bookings: Mapped[list["BookingSlot"]] = relationship(lazy="raise", back_populates="warehouse_slot")


class WarehouseInventory(Base, UUIDPKMixin):
    __tablename__ = "warehouse_inventory"
    __table_args__ = (UniqueConstraint("warehouse_id", "grain_type", name="uq_warehouse_grain"),)

    warehouse_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("warehouses.id", ondelete="CASCADE"), nullable=False
    )
    grain_type: Mapped[str] = mapped_column(String(80), nullable=False)
    quantity_kg: Mapped[float] = mapped_column(Numeric(14, 2), default=0, nullable=False)

    warehouse: Mapped["Warehouse"] = relationship(lazy="raise", back_populates="inventory")


class BookingSlot(Base, UUIDPKMixin, CreatedAtOnlyMixin):
    __tablename__ = "booking_slots"
    __table_args__ = (
        Index("ix_booking_slots_farmer_status", "farmer_id", "status"),
        Index("ix_booking_slots_slot_status", "warehouse_slot_id", "status"),
        Index("ix_booking_slots_status_created", "status", "created_at"),
    )

    farmer_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id"), nullable=False, index=True
    )
    crop_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("crops.id"), nullable=True, index=True
    )
    grain_sale_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("grain_sales.id"), nullable=True
    )
    warehouse_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("warehouses.id"), nullable=False
    )
    warehouse_slot_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("warehouse_slots.id"), nullable=True
    )
    booking_date: Mapped[date] = mapped_column(Date, nullable=False)
    delivery_address: Mapped[str] = mapped_column(Text, nullable=False)
    vehicle_number: Mapped[str | None] = mapped_column(String(30), nullable=True)
    grain_type: Mapped[str] = mapped_column(String(80), nullable=False)
    quantity_kg: Mapped[float] = mapped_column(Numeric(14, 2), nullable=False)
    status: Mapped[BookingStatus] = mapped_column(
        SAEnum(BookingStatus, name="booking_status", native_enum=False, values_callable=lambda e: [i.value for i in e]),
        default=BookingStatus.PENDING,
        nullable=False,
    )
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    warehouse_slot: Mapped["WarehouseSlot | None"] = relationship(lazy="raise", back_populates="bookings")

    @property
    def slot_time(self) -> str | None:
        try:
            slot = self.warehouse_slot
        except Exception:
            return None
        if slot is None:
            return None
        return f"{slot.start_time:%I:%M %p} - {slot.end_time:%I:%M %p}"


class WarehouseBatch(Base, UUIDPKMixin, TimestampMixin):
    """Batch-level warehouse inventory with lot numbers ({CROP}-{YEAR}-{SEQ})."""

    __tablename__ = "warehouse_batches"
    __table_args__ = (
        Index("ix_warehouse_batches_wh_grain", "warehouse_id", "grain_type"),
        Index("ix_warehouse_batches_inbound_date", "inbound_date"),
    )

    batch_number: Mapped[str] = mapped_column(String(40), unique=True, nullable=False, index=True)
    warehouse_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("warehouses.id", ondelete="CASCADE"), nullable=False, index=True
    )
    grain_sale_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("grain_sales.id", ondelete="SET NULL"), nullable=True, index=True
    )
    grain_type: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    quality_grade: Mapped[GrainGrade] = mapped_column(
        SAEnum(
            GrainGrade,
            name="batch_quality_grade",
            native_enum=False,
            values_callable=lambda e: [i.value for i in e],
        ),
        default=GrainGrade.A,
        nullable=False,
    )
    initial_quantity_kg: Mapped[float] = mapped_column(Numeric(14, 2), nullable=False)
    quantity_kg: Mapped[float] = mapped_column(Numeric(14, 2), nullable=False)
    storage_location: Mapped[str | None] = mapped_column(String(50), nullable=True)
    inbound_date: Mapped[date] = mapped_column(Date, nullable=False)
    unit_cost: Mapped[float] = mapped_column(Numeric(14, 2), default=0, nullable=False)
    valuation: Mapped[float] = mapped_column(Numeric(15, 2), default=0, nullable=False)
    low_stock_threshold_kg: Mapped[float] = mapped_column(
        Numeric(14, 2), default=100, server_default="100", nullable=False
    )

    warehouse: Mapped["Warehouse"] = relationship(lazy="raise")
    movements: Mapped[list["StockMovement"]] = relationship(
        lazy="raise", back_populates="batch", cascade="all, delete-orphan", passive_deletes=True
    )


class StockMovement(Base, UUIDPKMixin, CreatedAtOnlyMixin):
    """Immutable audit trail of warehouse batch stock changes."""

    __tablename__ = "stock_movements"
    __table_args__ = (
        Index("ix_stock_movements_batch_created", "batch_id", "created_at"),
        Index("ix_stock_movements_wh_created", "warehouse_id", "created_at"),
    )

    batch_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("warehouse_batches.id", ondelete="CASCADE"), nullable=False, index=True
    )
    warehouse_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("warehouses.id", ondelete="CASCADE"), nullable=False, index=True
    )
    movement_type: Mapped[StockMovementType] = mapped_column(
        SAEnum(
            StockMovementType,
            name="stock_movement_type",
            native_enum=False,
            values_callable=lambda e: [i.value for i in e],
        ),
        nullable=False,
    )
    quantity_kg: Mapped[float] = mapped_column(Numeric(14, 2), nullable=False)
    balance_after_kg: Mapped[float] = mapped_column(Numeric(14, 2), nullable=False)
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    reference_type: Mapped[str | None] = mapped_column(String(60), nullable=True)
    reference_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    actor_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )

    batch: Mapped["WarehouseBatch"] = relationship(lazy="raise", back_populates="movements")
