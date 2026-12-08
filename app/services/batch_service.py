"""Warehouse batch inventory and stock movement service (Tech Spec §5.2)."""
import re
import uuid
from datetime import date, datetime, timezone
from decimal import Decimal

from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import CapacityExceededError, NotFoundError, ValidationError
from app.models.enums import GrainGrade, NotificationType, StockMovementType, UserRole
from app.models.user import User
from app.models.warehouse import StockMovement, Warehouse, WarehouseBatch, WarehouseInventory
from app.schemas.common import PageParams
from app.services import audit_service, notification_service


def _crop_prefix(grain_type: str) -> str:
    cleaned = re.sub(r"[^A-Z0-9]", "", (grain_type or "").upper())
    return cleaned[:8] or "GRAIN"


async def generate_batch_number(
    db: AsyncSession, *, grain_type: str, year: int | None = None
) -> str:
    """Generate sequential Tech-Spec §5.2 batch ID: {CROP}-{YEAR}-{4-DIGIT}."""
    yr = year or datetime.now(timezone.utc).year
    try:
        async with db.begin_nested():
            seq_val = (await db.execute(text("SELECT nextval('warehouse_batch_seq')"))).scalar_one()
    except Exception:
        existing_count = (await db.execute(select(func.count()).select_from(WarehouseBatch))).scalar_one()
        seq_val = int(existing_count) + 1
    return f"{_crop_prefix(grain_type)}-{yr}-{int(seq_val):04d}"


async def _upsert_warehouse_inventory(
    db: AsyncSession, *, warehouse_id: uuid.UUID, grain_type: str, delta_kg: Decimal
) -> None:
    row = (
        await db.execute(
            select(WarehouseInventory)
            .where(
                WarehouseInventory.warehouse_id == warehouse_id,
                WarehouseInventory.grain_type == grain_type,
            )
            .with_for_update()
        )
    ).scalar_one_or_none()
    if row is None:
        if delta_kg > 0:
            db.add(
                WarehouseInventory(
                    warehouse_id=warehouse_id,
                    grain_type=grain_type,
                    quantity_kg=delta_kg,
                )
            )
    else:
        row.quantity_kg = max(Decimal("0"), Decimal(row.quantity_kg or 0) + delta_kg)


async def create_batch(
    db: AsyncSession,
    *,
    actor: User,
    warehouse_id: uuid.UUID,
    grain_type: str,
    quality_grade: GrainGrade,
    quantity_kg: Decimal,
    unit_cost: Decimal = Decimal("0"),
    storage_location: str | None = None,
    inbound_date: date | None = None,
    low_stock_threshold_kg: Decimal = Decimal("100"),
    grain_sale_id: uuid.UUID | None = None,
    reason: str | None = None,
    sync_inventory: bool = True,
) -> WarehouseBatch:
    if quantity_kg <= Decimal("0"):
        raise ValidationError("quantity_kg must be greater than zero")
    if unit_cost < Decimal("0"):
        raise ValidationError("unit_cost cannot be negative")

    warehouse = (
        await db.execute(select(Warehouse).where(Warehouse.id == warehouse_id).with_for_update())
    ).scalar_one_or_none()
    if warehouse is None:
        raise NotFoundError("Warehouse not found")

    if sync_inventory:
        if Decimal(warehouse.current_load_kg or 0) + quantity_kg > Decimal(warehouse.total_capacity_kg):
            raise CapacityExceededError(
                "Adding this batch would exceed the warehouse's total capacity",
                details={
                    "capacity_kg": str(warehouse.total_capacity_kg),
                    "current_load_kg": str(warehouse.current_load_kg),
                    "requested_kg": str(quantity_kg),
                },
            )
        warehouse.current_load_kg = Decimal(warehouse.current_load_kg or 0) + quantity_kg
        await _upsert_warehouse_inventory(
            db, warehouse_id=warehouse_id, grain_type=grain_type, delta_kg=quantity_kg
        )

    eff_date = inbound_date or datetime.now(timezone.utc).date()
    batch_number = await generate_batch_number(db, grain_type=grain_type, year=eff_date.year)
    valuation = (quantity_kg * unit_cost).quantize(Decimal("0.01"))

    batch = WarehouseBatch(
        batch_number=batch_number,
        warehouse_id=warehouse_id,
        grain_sale_id=grain_sale_id,
        grain_type=grain_type,
        quality_grade=quality_grade,
        initial_quantity_kg=quantity_kg,
        quantity_kg=quantity_kg,
        storage_location=storage_location,
        inbound_date=eff_date,
        unit_cost=unit_cost,
        valuation=valuation,
        low_stock_threshold_kg=low_stock_threshold_kg,
    )
    db.add(batch)
    await db.flush()

    db.add(
        StockMovement(
            batch_id=batch.id,
            warehouse_id=warehouse_id,
            movement_type=StockMovementType.INBOUND,
            quantity_kg=quantity_kg,
            balance_after_kg=quantity_kg,
            reason=reason or ("Procurement inbound" if grain_sale_id else "Manual batch creation"),
            reference_type="grain_sale" if grain_sale_id else "warehouse_batch",
            reference_id=grain_sale_id or batch.id,
            actor_id=actor.id,
        )
    )

    await audit_service.record(
        db,
        actor_id=actor.id,
        action="warehouse_batch.create",
        entity_type="warehouse_batch",
        entity_id=batch.id,
        new_value={
            "batch_number": batch.batch_number,
            "warehouse_id": str(warehouse_id),
            "grain_type": grain_type,
            "quantity_kg": str(quantity_kg),
            "valuation": str(valuation),
        },
    )
    await db.flush()
    await db.refresh(batch)
    return batch


async def adjust_batch_stock(
    db: AsyncSession,
    *,
    actor: User,
    batch_id: uuid.UUID,
    movement_type: StockMovementType,
    quantity_kg: Decimal,
    reason: str,
    storage_location: str | None = None,
) -> WarehouseBatch:
    batch = (
        await db.execute(select(WarehouseBatch).where(WarehouseBatch.id == batch_id).with_for_update())
    ).scalar_one_or_none()
    if batch is None:
        raise NotFoundError("Warehouse batch not found")

    warehouse = (
        await db.execute(select(Warehouse).where(Warehouse.id == batch.warehouse_id).with_for_update())
    ).scalar_one_or_none()
    if warehouse is None:
        raise NotFoundError("Warehouse not found")

    if movement_type == StockMovementType.INBOUND:
        if quantity_kg <= Decimal("0"):
            raise ValidationError("quantity_kg must be greater than zero for inbound movements")
        delta = quantity_kg
    elif movement_type == StockMovementType.OUTBOUND:
        if quantity_kg <= Decimal("0"):
            raise ValidationError("quantity_kg must be greater than zero for outbound movements")
        delta = -quantity_kg
    else:
        if quantity_kg == Decimal("0"):
            raise ValidationError("quantity_kg must be non-zero for adjustments")
        delta = quantity_kg

    current_qty = Decimal(batch.quantity_kg or 0)
    new_qty = current_qty + delta
    if new_qty < Decimal("0"):
        raise ValidationError(
            "Insufficient batch stock for this movement",
            details={"available_kg": str(current_qty), "delta_kg": str(delta)},
        )

    if delta > Decimal("0"):
        if Decimal(warehouse.current_load_kg or 0) + delta > Decimal(warehouse.total_capacity_kg):
            raise CapacityExceededError(
                "Adding this quantity would exceed the warehouse's total capacity",
                details={
                    "capacity_kg": str(warehouse.total_capacity_kg),
                    "current_load_kg": str(warehouse.current_load_kg),
                    "requested_kg": str(delta),
                },
            )

    old_qty = current_qty
    batch.quantity_kg = new_qty
    batch.valuation = (new_qty * Decimal(batch.unit_cost or 0)).quantize(Decimal("0.01"))
    if storage_location is not None:
        batch.storage_location = storage_location

    warehouse.current_load_kg = max(Decimal("0"), Decimal(warehouse.current_load_kg or 0) + delta)
    await _upsert_warehouse_inventory(
        db, warehouse_id=batch.warehouse_id, grain_type=batch.grain_type, delta_kg=delta
    )

    db.add(
        StockMovement(
            batch_id=batch.id,
            warehouse_id=batch.warehouse_id,
            movement_type=movement_type,
            quantity_kg=delta,
            balance_after_kg=new_qty,
            reason=reason,
            reference_type="warehouse_batch",
            reference_id=batch.id,
            actor_id=actor.id,
        )
    )

    if new_qty <= Decimal(batch.low_stock_threshold_kg or 0):
        await notification_service.notify_roles(
            db,
            roles=[UserRole.SUPER_ADMIN, UserRole.MANAGER],
            title="Warehouse low stock alert",
            message=f"Batch {batch.batch_number} ({batch.grain_type}) is low: {new_qty} kg remaining.",
            type_=NotificationType.WARNING,
            reference_type="warehouse_batch",
            reference_id=batch.id,
        )

    await audit_service.record(
        db,
        actor_id=actor.id,
        action="warehouse_batch.adjust",
        entity_type="warehouse_batch",
        entity_id=batch.id,
        old_value={"quantity_kg": str(old_qty)},
        new_value={"quantity_kg": str(new_qty), "movement_type": movement_type.value, "reason": reason},
    )
    await db.flush()
    await db.refresh(batch)
    return batch


async def list_batches(
    db: AsyncSession,
    *,
    warehouse_id: uuid.UUID | None = None,
    grain_type: str | None = None,
    low_stock_only: bool = False,
    params: PageParams,
) -> tuple[list[WarehouseBatch], int]:
    base = select(WarehouseBatch)
    if warehouse_id is not None:
        base = base.where(WarehouseBatch.warehouse_id == warehouse_id)
    if grain_type:
        base = base.where(WarehouseBatch.grain_type.ilike(grain_type.strip()))
    if low_stock_only:
        base = base.where(WarehouseBatch.quantity_kg <= WarehouseBatch.low_stock_threshold_kg)

    total = (
        await db.execute(select(func.count()).select_from(base.with_only_columns(WarehouseBatch.id).subquery()))
    ).scalar_one()
    rows = (
        await db.execute(
            base.order_by(WarehouseBatch.created_at.desc())
            .offset((params.page - 1) * params.page_size)
            .limit(params.page_size)
        )
    ).scalars().all()
    return list(rows), int(total)


async def get_batch(db: AsyncSession, *, batch_id: uuid.UUID) -> WarehouseBatch:
    batch = await db.get(WarehouseBatch, batch_id)
    if batch is None:
        raise NotFoundError("Warehouse batch not found")
    return batch


async def list_movements(
    db: AsyncSession, *, batch_id: uuid.UUID, params: PageParams
) -> tuple[list[StockMovement], int]:
    await get_batch(db, batch_id=batch_id)
    base = select(StockMovement).where(StockMovement.batch_id == batch_id)
    total = (
        await db.execute(select(func.count()).select_from(base.with_only_columns(StockMovement.id).subquery()))
    ).scalar_one()
    rows = (
        await db.execute(
            base.order_by(StockMovement.created_at.desc())
            .offset((params.page - 1) * params.page_size)
            .limit(params.page_size)
        )
    ).scalars().all()
    return list(rows), int(total)


async def list_low_stock_batches(
    db: AsyncSession, *, warehouse_id: uuid.UUID | None = None
) -> list[WarehouseBatch]:
    q = select(WarehouseBatch).where(
        WarehouseBatch.quantity_kg <= WarehouseBatch.low_stock_threshold_kg
    )
    if warehouse_id is not None:
        q = q.where(WarehouseBatch.warehouse_id == warehouse_id)
    rows = (await db.execute(q.order_by(WarehouseBatch.quantity_kg.asc()))).scalars().all()
    return list(rows)
