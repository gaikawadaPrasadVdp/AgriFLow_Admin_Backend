"""Visitor Management service (Tech Spec §6.3)."""
import uuid
from datetime import date, datetime, time, timedelta, timezone

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import InvalidStateTransitionError, NotFoundError, ValidationError
from app.models.enums import NotificationType, UserRole, UserStatus, VisitorPurpose, VisitorStatus
from app.models.user import User
from app.models.visitor import Visitor
from app.models.warehouse import Warehouse
from app.schemas.common import PageParams
from app.services import audit_service, notification_service

_VALID_TRANSITIONS: dict[VisitorStatus, set[VisitorStatus]] = {
    VisitorStatus.SCHEDULED: {
        VisitorStatus.CHECKED_IN,
        VisitorStatus.COMPLETED,
        VisitorStatus.CANCELLED,
    },
    VisitorStatus.CHECKED_IN: {
        VisitorStatus.COMPLETED,
        VisitorStatus.CANCELLED,
    },
    VisitorStatus.COMPLETED: set(),
    VisitorStatus.CANCELLED: set(),
}


async def _validate_refs(
    db: AsyncSession,
    *,
    assigned_manager_id: uuid.UUID | None,
    warehouse_id: uuid.UUID | None,
) -> None:
    if assigned_manager_id is not None:
        mgr = await db.get(User, assigned_manager_id)
        if (
            mgr is None
            or mgr.role not in (UserRole.MANAGER, UserRole.SUPER_ADMIN)
            or mgr.status != UserStatus.ACTIVE
        ):
            raise ValidationError("assigned_manager_id must reference an active manager or admin")
    if warehouse_id is not None:
        wh = await db.get(Warehouse, warehouse_id)
        if wh is None:
            raise NotFoundError("Warehouse not found")


async def create_visitor(
    db: AsyncSession,
    *,
    actor: User,
    visitor_name: str,
    contact_number: str,
    purpose: VisitorPurpose,
    visit_datetime: datetime,
    assigned_manager_id: uuid.UUID | None = None,
    warehouse_id: uuid.UUID | None = None,
    notes: str | None = None,
) -> Visitor:
    await _validate_refs(
        db, assigned_manager_id=assigned_manager_id, warehouse_id=warehouse_id
    )
    resolved_manager_id = assigned_manager_id or actor.id

    visitor = Visitor(
        visitor_name=visitor_name,
        contact_number=contact_number,
        purpose=purpose,
        visit_datetime=visit_datetime,
        assigned_manager_id=resolved_manager_id,
        warehouse_id=warehouse_id,
        status=VisitorStatus.SCHEDULED,
        notes=notes,
        created_by=actor.id,
    )
    db.add(visitor)
    await db.flush()

    await notification_service.notify_roles(
        db,
        roles=[UserRole.SUPER_ADMIN],
        title="Visitor appointment scheduled",
        message=f"{visitor_name} scheduled ({purpose.value}) for {visit_datetime.strftime('%Y-%m-%d %H:%M UTC')}.",
        type_=NotificationType.INFO,
        reference_type="visitor",
        reference_id=visitor.id,
    )
    await audit_service.record(
        db,
        actor_id=actor.id,
        action="visitor.create",
        entity_type="visitor",
        entity_id=visitor.id,
        new_value={
            "visitor_name": visitor_name,
            "purpose": purpose.value,
            "visit_datetime": visit_datetime.isoformat(),
        },
    )
    await db.flush()
    await db.refresh(visitor)
    return visitor


async def update_visitor(
    db: AsyncSession,
    *,
    actor: User,
    visitor_id: uuid.UUID,
    status: VisitorStatus | None = None,
    visit_datetime: datetime | None = None,
    assigned_manager_id: uuid.UUID | None = None,
    notes: str | None = None,
) -> Visitor:
    visitor = (
        await db.execute(select(Visitor).where(Visitor.id == visitor_id).with_for_update())
    ).scalar_one_or_none()
    if visitor is None:
        raise NotFoundError("Visitor record not found")

    if assigned_manager_id is not None:
        await _validate_refs(db, assigned_manager_id=assigned_manager_id, warehouse_id=None)
        visitor.assigned_manager_id = assigned_manager_id

    old_status = visitor.status
    if status is not None and status != old_status:
        allowed = _VALID_TRANSITIONS.get(old_status, set())
        if status not in allowed:
            raise InvalidStateTransitionError(
                f"Cannot transition visitor from {old_status.value} to {status.value}",
                details={"from": old_status.value, "to": status.value},
            )
        visitor.status = status

    if visit_datetime is not None:
        visitor.visit_datetime = visit_datetime
    if notes is not None:
        visitor.notes = notes

    await audit_service.record(
        db,
        actor_id=actor.id,
        action="visitor.update",
        entity_type="visitor",
        entity_id=visitor.id,
        old_value={"status": old_status.value},
        new_value={"status": visitor.status.value},
    )
    await db.flush()
    await db.refresh(visitor)
    return visitor


async def list_visitors(
    db: AsyncSession,
    *,
    status: VisitorStatus | None = None,
    purpose: VisitorPurpose | None = None,
    visit_date: date | None = None,
    assigned_manager_id: uuid.UUID | None = None,
    warehouse_id: uuid.UUID | None = None,
    params: PageParams,
) -> tuple[list[Visitor], int]:
    base = select(Visitor)
    if status is not None:
        base = base.where(Visitor.status == status)
    if purpose is not None:
        base = base.where(Visitor.purpose == purpose)
    if visit_date is not None:
        day_start = datetime.combine(visit_date, time.min, tzinfo=timezone.utc)
        day_end = day_start + timedelta(days=1)
        base = base.where(Visitor.visit_datetime >= day_start, Visitor.visit_datetime < day_end)
    if assigned_manager_id is not None:
        base = base.where(Visitor.assigned_manager_id == assigned_manager_id)
    if warehouse_id is not None:
        base = base.where(Visitor.warehouse_id == warehouse_id)

    total = (
        await db.execute(select(func.count()).select_from(base.with_only_columns(Visitor.id).subquery()))
    ).scalar_one()
    rows = (
        await db.execute(
            base.order_by(Visitor.visit_datetime.desc())
            .offset((params.page - 1) * params.page_size)
            .limit(params.page_size)
        )
    ).scalars().all()
    return list(rows), int(total)


async def get_visitor(db: AsyncSession, *, visitor_id: uuid.UUID) -> Visitor:
    visitor = await db.get(Visitor, visitor_id)
    if visitor is None:
        raise NotFoundError("Visitor record not found")
    return visitor


async def get_visitor_analytics(
    db: AsyncSession, *, target_date: date | None = None, warehouse_id: uuid.UUID | None = None
) -> dict:
    ref_day = target_date or datetime.now(timezone.utc).date()
    day_start = datetime.combine(ref_day, time.min, tzinfo=timezone.utc)
    day_end = day_start + timedelta(days=1)
    month_start = datetime.combine(ref_day.replace(day=1), time.min, tzinfo=timezone.utc)
    if ref_day.month == 12:
        month_end = datetime.combine(date(ref_day.year + 1, 1, 1), time.min, tzinfo=timezone.utc)
    else:
        month_end = datetime.combine(date(ref_day.year, ref_day.month + 1, 1), time.min, tzinfo=timezone.utc)

    base_filters = []
    if warehouse_id is not None:
        base_filters.append(Visitor.warehouse_id == warehouse_id)

    today_count = (
        await db.execute(
            select(func.count(Visitor.id)).where(
                *base_filters,
                Visitor.visit_datetime >= day_start,
                Visitor.visit_datetime < day_end,
            )
        )
    ).scalar_one()
    month_count = (
        await db.execute(
            select(func.count(Visitor.id)).where(
                *base_filters,
                Visitor.visit_datetime >= month_start,
                Visitor.visit_datetime < month_end,
            )
        )
    ).scalar_one()
    total_count = (
        await db.execute(select(func.count(Visitor.id)).where(*base_filters))
    ).scalar_one()

    purpose_rows = (
        await db.execute(
            select(Visitor.purpose, func.count(Visitor.id))
            .where(*base_filters)
            .group_by(Visitor.purpose)
        )
    ).all()
    status_rows = (
        await db.execute(
            select(Visitor.status, func.count(Visitor.id))
            .where(*base_filters)
            .group_by(Visitor.status)
        )
    ).all()

    return {
        "date": ref_day,
        "today_count": int(today_count),
        "month_count": int(month_count),
        "total_count": int(total_count),
        "by_purpose": {
            (r[0].value if hasattr(r[0], "value") else str(r[0])): int(r[1]) for r in purpose_rows
        },
        "by_status": {
            (r[0].value if hasattr(r[0], "value") else str(r[0])): int(r[1]) for r in status_rows
        },
    }
