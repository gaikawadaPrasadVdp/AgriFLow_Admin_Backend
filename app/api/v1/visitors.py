import uuid
from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.dependencies import Pagination, require_permission
from app.models.enums import VisitorPurpose, VisitorStatus
from app.models.user import User
from app.schemas.common import PaginatedResponse, SuccessResponse
from app.schemas.common import Pagination as PaginationSchema
from app.schemas.visitor import (
    VisitorAnalyticsResponse,
    VisitorCreate,
    VisitorPublic,
    VisitorUpdate,
)
from app.services import visitor_service

router = APIRouter(prefix="/visitors", tags=["visitors"])


@router.get("/analytics", response_model=SuccessResponse[VisitorAnalyticsResponse])
async def get_visitor_analytics(
    _: Annotated[object, Depends(require_permission("visitor.manage"))],
    db: Annotated[AsyncSession, Depends(get_db)],
    target_date: date | None = Query(default=None),
    warehouse_id: uuid.UUID | None = Query(default=None),
):
    data = await visitor_service.get_visitor_analytics(
        db, target_date=target_date, warehouse_id=warehouse_id
    )
    return SuccessResponse(data=VisitorAnalyticsResponse(**data))


@router.post("", response_model=SuccessResponse[VisitorPublic], status_code=201)
async def create_visitor(
    body: VisitorCreate,
    actor: Annotated[User, Depends(require_permission("visitor.manage"))],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    visitor = await visitor_service.create_visitor(
        db,
        actor=actor,
        visitor_name=body.visitor_name,
        contact_number=body.contact_number,
        purpose=body.purpose,
        visit_datetime=body.visit_datetime,
        assigned_manager_id=body.assigned_manager_id,
        warehouse_id=body.warehouse_id,
        notes=body.notes,
    )
    return SuccessResponse(data=VisitorPublic.model_validate(visitor))


@router.get("", response_model=PaginatedResponse[VisitorPublic])
async def list_visitors(
    params: Pagination,
    _: Annotated[object, Depends(require_permission("visitor.manage"))],
    db: Annotated[AsyncSession, Depends(get_db)],
    status: VisitorStatus | None = Query(default=None),
    purpose: VisitorPurpose | None = Query(default=None),
    visit_date: date | None = Query(default=None),
    assigned_manager_id: uuid.UUID | None = Query(default=None),
    warehouse_id: uuid.UUID | None = Query(default=None),
):
    visitors, total = await visitor_service.list_visitors(
        db,
        status=status,
        purpose=purpose,
        visit_date=visit_date,
        assigned_manager_id=assigned_manager_id,
        warehouse_id=warehouse_id,
        params=params,
    )
    total_pages = (total + params.page_size - 1) // params.page_size if total else 0
    return PaginatedResponse(
        data=[VisitorPublic.model_validate(v) for v in visitors],
        pagination=PaginationSchema(
            page=params.page, page_size=params.page_size, total=total, total_pages=total_pages
        ),
    )


@router.get("/{visitor_id}", response_model=SuccessResponse[VisitorPublic])
async def get_visitor(
    visitor_id: uuid.UUID,
    _: Annotated[object, Depends(require_permission("visitor.manage"))],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    visitor = await visitor_service.get_visitor(db, visitor_id=visitor_id)
    return SuccessResponse(data=VisitorPublic.model_validate(visitor))


@router.patch("/{visitor_id}", response_model=SuccessResponse[VisitorPublic])
async def update_visitor(
    visitor_id: uuid.UUID,
    body: VisitorUpdate,
    actor: Annotated[User, Depends(require_permission("visitor.manage"))],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    visitor = await visitor_service.update_visitor(
        db,
        actor=actor,
        visitor_id=visitor_id,
        status=body.status,
        visit_datetime=body.visit_datetime,
        assigned_manager_id=body.assigned_manager_id,
        notes=body.notes,
    )
    return SuccessResponse(data=VisitorPublic.model_validate(visitor))
