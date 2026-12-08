import uuid
from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.dependencies import Pagination, require_permission
from app.models.enums import UserRole
from app.models.user import User
from app.schemas.common import PaginatedResponse, SuccessResponse
from app.schemas.common import Pagination as PaginationSchema
from app.schemas.warehouse import (
    BatchStockAdjustRequest,
    StockMovementPublic,
    WarehouseBatchCreate,
    WarehouseBatchPublic,
    WarehouseCreate,
    WarehouseInventoryAdd,
    WarehouseInventoryPublic,
    WarehousePublic,
    WarehouseSlotCreate,
    WarehouseSlotPublic,
    WarehouseSlotUpdate,
    WarehouseUpdate,
)
from app.services import batch_service, booking_service

router = APIRouter(prefix="/warehouses", tags=["warehouses"])
slots_router = APIRouter(prefix="/warehouse-slots", tags=["warehouses"])


@router.get("", response_model=SuccessResponse[list[WarehousePublic]])
async def list_warehouses(
    actor: Annotated[User, Depends(require_permission("warehouse.read"))],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    warehouses = await booking_service.list_warehouses(
        db, include_inactive=(actor.role != UserRole.FARMER)
    )
    return SuccessResponse(data=[WarehousePublic.model_validate(w) for w in warehouses])


@router.post("", response_model=SuccessResponse[WarehousePublic], status_code=201)
async def create_warehouse(
    body: WarehouseCreate,
    actor: Annotated[object, Depends(require_permission("warehouse.create"))],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    warehouse = await booking_service.create_warehouse(
        db, actor=actor, name=body.name, address=body.address,
        total_capacity_kg=body.total_capacity_kg, location=body.location,
        contact_number=body.contact_number, manager_id=body.manager_id,
    )
    return SuccessResponse(data=WarehousePublic.model_validate(warehouse))


@router.get("/batches", response_model=PaginatedResponse[WarehouseBatchPublic])
async def list_all_batches(
    params: Pagination,
    _: Annotated[object, Depends(require_permission("warehouse.manage"))],
    db: Annotated[AsyncSession, Depends(get_db)],
    warehouse_id: uuid.UUID | None = Query(default=None),
    grain_type: str | None = Query(default=None),
    low_stock_only: bool = Query(default=False),
):
    batches, total = await batch_service.list_batches(
        db,
        warehouse_id=warehouse_id,
        grain_type=grain_type,
        low_stock_only=low_stock_only,
        params=params,
    )
    total_pages = (total + params.page_size - 1) // params.page_size if total else 0
    return PaginatedResponse(
        data=[WarehouseBatchPublic.model_validate(b) for b in batches],
        pagination=PaginationSchema(
            page=params.page, page_size=params.page_size, total=total, total_pages=total_pages
        ),
    )


@router.get("/low-stock", response_model=SuccessResponse[list[WarehouseBatchPublic]])
async def list_low_stock_batches(
    _: Annotated[object, Depends(require_permission("warehouse.manage"))],
    db: Annotated[AsyncSession, Depends(get_db)],
    warehouse_id: uuid.UUID | None = Query(default=None),
):
    batches = await batch_service.list_low_stock_batches(db, warehouse_id=warehouse_id)
    return SuccessResponse(data=[WarehouseBatchPublic.model_validate(b) for b in batches])


@router.get("/batches/{batch_id}", response_model=SuccessResponse[WarehouseBatchPublic])
async def get_batch(
    batch_id: uuid.UUID,
    _: Annotated[object, Depends(require_permission("warehouse.manage"))],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    batch = await batch_service.get_batch(db, batch_id=batch_id)
    return SuccessResponse(data=WarehouseBatchPublic.model_validate(batch))


@router.post("/batches/{batch_id}/adjust", response_model=SuccessResponse[WarehouseBatchPublic])
async def adjust_batch_stock(
    batch_id: uuid.UUID,
    body: BatchStockAdjustRequest,
    actor: Annotated[User, Depends(require_permission("warehouse.manage"))],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    batch = await batch_service.adjust_batch_stock(
        db,
        actor=actor,
        batch_id=batch_id,
        movement_type=body.movement_type,
        quantity_kg=body.quantity_kg,
        reason=body.reason,
        storage_location=body.storage_location,
    )
    return SuccessResponse(data=WarehouseBatchPublic.model_validate(batch))


@router.get("/batches/{batch_id}/movements", response_model=PaginatedResponse[StockMovementPublic])
async def list_batch_movements(
    batch_id: uuid.UUID,
    params: Pagination,
    _: Annotated[object, Depends(require_permission("warehouse.manage"))],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    movements, total = await batch_service.list_movements(db, batch_id=batch_id, params=params)
    total_pages = (total + params.page_size - 1) // params.page_size if total else 0
    return PaginatedResponse(
        data=[StockMovementPublic.model_validate(m) for m in movements],
        pagination=PaginationSchema(
            page=params.page, page_size=params.page_size, total=total, total_pages=total_pages
        ),
    )


@router.get("/{warehouse_id}/batches", response_model=PaginatedResponse[WarehouseBatchPublic])
async def list_warehouse_batches(
    warehouse_id: uuid.UUID,
    params: Pagination,
    _: Annotated[object, Depends(require_permission("warehouse.manage"))],
    db: Annotated[AsyncSession, Depends(get_db)],
    grain_type: str | None = Query(default=None),
    low_stock_only: bool = Query(default=False),
):
    batches, total = await batch_service.list_batches(
        db,
        warehouse_id=warehouse_id,
        grain_type=grain_type,
        low_stock_only=low_stock_only,
        params=params,
    )
    total_pages = (total + params.page_size - 1) // params.page_size if total else 0
    return PaginatedResponse(
        data=[WarehouseBatchPublic.model_validate(b) for b in batches],
        pagination=PaginationSchema(
            page=params.page, page_size=params.page_size, total=total, total_pages=total_pages
        ),
    )


@router.post(
    "/{warehouse_id}/batches",
    response_model=SuccessResponse[WarehouseBatchPublic],
    status_code=201,
)
async def create_warehouse_batch(
    warehouse_id: uuid.UUID,
    body: WarehouseBatchCreate,
    actor: Annotated[User, Depends(require_permission("warehouse.manage"))],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    batch = await batch_service.create_batch(
        db,
        actor=actor,
        warehouse_id=warehouse_id,
        grain_type=body.grain_type,
        quality_grade=body.quality_grade,
        quantity_kg=body.quantity_kg,
        unit_cost=body.unit_cost,
        storage_location=body.storage_location,
        inbound_date=body.inbound_date,
        low_stock_threshold_kg=body.low_stock_threshold_kg,
        reason=body.reason,
        sync_inventory=True,
    )
    return SuccessResponse(data=WarehouseBatchPublic.model_validate(batch))


@router.get("/{warehouse_id}", response_model=SuccessResponse[WarehousePublic])
async def get_warehouse(
    warehouse_id: uuid.UUID,
    _: Annotated[object, Depends(require_permission("warehouse.manage"))],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    warehouse = await booking_service.get_warehouse(
        db, warehouse_id=warehouse_id, include_inactive=True
    )
    return SuccessResponse(data=WarehousePublic.model_validate(warehouse))


@router.patch("/{warehouse_id}", response_model=SuccessResponse[WarehousePublic])
async def update_warehouse(
    warehouse_id: uuid.UUID,
    body: WarehouseUpdate,
    actor: Annotated[object, Depends(require_permission("warehouse.manage"))],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    warehouse = await booking_service.update_warehouse(
        db, actor=actor, warehouse_id=warehouse_id, **body.model_dump(exclude_unset=True)
    )
    return SuccessResponse(data=WarehousePublic.model_validate(warehouse))


@router.delete("/{warehouse_id}", status_code=204)
async def delete_warehouse(
    warehouse_id: uuid.UUID,
    actor: Annotated[object, Depends(require_permission("warehouse.create"))],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    await booking_service.delete_warehouse(db, actor=actor, warehouse_id=warehouse_id)


@router.get(
    "/{warehouse_id}/inventory",
    response_model=SuccessResponse[list[WarehouseInventoryPublic]],
)
async def get_inventory(
    warehouse_id: uuid.UUID,
    _: Annotated[object, Depends(require_permission("warehouse.manage"))],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    inventory = await booking_service.get_warehouse_inventory(db, warehouse_id=warehouse_id)
    return SuccessResponse(data=[WarehouseInventoryPublic.model_validate(i) for i in inventory])


@router.post(
    "/{warehouse_id}/inventory",
    response_model=SuccessResponse[WarehouseInventoryPublic],
    status_code=201,
)
async def add_inventory(
    warehouse_id: uuid.UUID,
    body: WarehouseInventoryAdd,
    actor: Annotated[object, Depends(require_permission("warehouse.manage"))],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    row = await booking_service.add_inventory(
        db, actor=actor, warehouse_id=warehouse_id,
        grain_type=body.grain_type, quantity_kg=body.quantity_kg,
    )
    return SuccessResponse(data=WarehouseInventoryPublic.model_validate(row))


@router.get("/{warehouse_id}/slots", response_model=SuccessResponse[list[WarehouseSlotPublic]])
async def list_slots(
    warehouse_id: uuid.UUID,
    _: Annotated[object, Depends(require_permission("warehouse.read"))],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    slots = await booking_service.list_slots(db, warehouse_id=warehouse_id)
    return SuccessResponse(data=[WarehouseSlotPublic.model_validate(s) for s in slots])


@slots_router.get("", response_model=SuccessResponse[list[WarehouseSlotPublic]])
async def list_warehouse_slots(
    actor: Annotated[object, Depends(require_permission("warehouse.read"))],
    db: Annotated[AsyncSession, Depends(get_db)],
    warehouse_id: uuid.UUID | None = Query(None),
    slot_date: date | None = Query(None, alias="date"),
):
    slots = await booking_service.list_slots_filtered(
        db,
        warehouse_id=warehouse_id,
        slot_date=slot_date,
        include_inactive=actor.role.value != "farmer",
    )
    return SuccessResponse(data=[WarehouseSlotPublic.model_validate(s) for s in slots])


@slots_router.post("", response_model=SuccessResponse[WarehouseSlotPublic], status_code=201)
async def create_warehouse_slot(
    body: WarehouseSlotCreate,
    actor: Annotated[object, Depends(require_permission("warehouse.manage"))],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    slot = await booking_service.create_slot(
        db, actor=actor, warehouse_id=body.warehouse_id, slot_date=body.slot_date,
        start_time=body.start_time, end_time=body.end_time, capacity_kg=body.capacity_kg,
    )
    return SuccessResponse(data=WarehouseSlotPublic.model_validate(slot))


@slots_router.patch("/{slot_id}", response_model=SuccessResponse[WarehouseSlotPublic])
async def update_warehouse_slot(
    slot_id: uuid.UUID,
    body: WarehouseSlotUpdate,
    actor: Annotated[object, Depends(require_permission("warehouse.manage"))],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    slot = await booking_service.update_slot(
        db, actor=actor, slot_id=slot_id, status=body.status, capacity_kg=body.capacity_kg
    )
    return SuccessResponse(data=WarehouseSlotPublic.model_validate(slot))


@slots_router.delete("/{slot_id}", status_code=204)
async def delete_warehouse_slot(
    slot_id: uuid.UUID,
    actor: Annotated[object, Depends(require_permission("warehouse.manage"))],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    await booking_service.delete_slot(db, actor=actor, slot_id=slot_id)
