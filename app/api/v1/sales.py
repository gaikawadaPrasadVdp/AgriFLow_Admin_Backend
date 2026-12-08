import uuid
from datetime import date
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.dependencies import Pagination, require_permission
from app.models.enums import SalesOrderStatus
from app.models.user import User
from app.schemas.common import PaginatedResponse, SuccessResponse
from app.schemas.common import Pagination as PaginationSchema
from app.schemas.sales import (
    SalesOrderCreate,
    SalesOrderPublic,
    SalesOrderStatusUpdate,
    SalesReportResponse,
)
from app.services import sales_service

router = APIRouter(prefix="/sales", tags=["sales"])


@router.get("/reports/summary", response_model=SuccessResponse[SalesReportResponse])
async def get_sales_report(
    _: Annotated[object, Depends(require_permission("sales.manage"))],
    db: Annotated[AsyncSession, Depends(get_db)],
    period: Literal["daily", "monthly", "annual"] = Query(default="monthly"),
    target_date: date | None = Query(default=None),
    month: str | None = Query(default=None, pattern=r"^\d{4}-\d{2}$"),
    year: int | None = Query(default=None, ge=2000, le=2100),
    start_date: date | None = Query(default=None),
    end_date: date | None = Query(default=None),
    warehouse_id: uuid.UUID | None = Query(default=None),
):
    report = await sales_service.get_sales_report(
        db,
        period=period,
        target_date=target_date,
        month=month,
        year=year,
        start_date=start_date,
        end_date=end_date,
        warehouse_id=warehouse_id,
    )
    return SuccessResponse(data=SalesReportResponse(**report))


@router.post("", response_model=SuccessResponse[SalesOrderPublic], status_code=201)
async def create_sales_order(
    body: SalesOrderCreate,
    actor: Annotated[User, Depends(require_permission("sales.manage"))],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    order = await sales_service.create_sales_order(
        db,
        actor=actor,
        batch_id=body.batch_id,
        buyer_name=body.buyer_name,
        buyer_contact=body.buyer_contact,
        quantity_kg=body.quantity_kg,
        selling_price_per_kg=body.selling_price_per_kg,
        sale_date=body.sale_date,
        notes=body.notes,
    )
    return SuccessResponse(data=SalesOrderPublic.model_validate(order))


@router.get("", response_model=PaginatedResponse[SalesOrderPublic])
async def list_sales_orders(
    params: Pagination,
    _: Annotated[object, Depends(require_permission("sales.manage"))],
    db: Annotated[AsyncSession, Depends(get_db)],
    status: SalesOrderStatus | None = Query(default=None),
    grain_type: str | None = Query(default=None),
    warehouse_id: uuid.UUID | None = Query(default=None),
    start_date: date | None = Query(default=None),
    end_date: date | None = Query(default=None),
):
    orders, total = await sales_service.list_sales_orders(
        db,
        status=status,
        grain_type=grain_type,
        warehouse_id=warehouse_id,
        start_date=start_date,
        end_date=end_date,
        params=params,
    )
    total_pages = (total + params.page_size - 1) // params.page_size if total else 0
    return PaginatedResponse(
        data=[SalesOrderPublic.model_validate(o) for o in orders],
        pagination=PaginationSchema(
            page=params.page, page_size=params.page_size, total=total, total_pages=total_pages
        ),
    )


@router.get("/{order_id}", response_model=SuccessResponse[SalesOrderPublic])
async def get_sales_order(
    order_id: uuid.UUID,
    _: Annotated[object, Depends(require_permission("sales.manage"))],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    order = await sales_service.get_sales_order(db, order_id=order_id)
    return SuccessResponse(data=SalesOrderPublic.model_validate(order))


@router.patch("/{order_id}/status", response_model=SuccessResponse[SalesOrderPublic])
async def update_sales_order_status(
    order_id: uuid.UUID,
    body: SalesOrderStatusUpdate,
    actor: Annotated[User, Depends(require_permission("sales.manage"))],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    order = await sales_service.update_sales_order_status(
        db, actor=actor, order_id=order_id, new_status=body.status, notes=body.notes
    )
    return SuccessResponse(data=SalesOrderPublic.model_validate(order))
