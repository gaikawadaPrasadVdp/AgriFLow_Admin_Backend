"""Market Sales Orders & Profit Analytics service (Tech Spec §5.3)."""
import calendar
import uuid
from datetime import date, datetime, timezone
from decimal import Decimal

from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import InvalidStateTransitionError, NotFoundError, ValidationError
from app.models.enums import SalesOrderStatus, StockMovementType
from app.models.sales import SalesOrder
from app.models.user import User
from app.models.warehouse import WarehouseBatch
from app.schemas.common import PageParams
from app.services import audit_service, batch_service

_VALID_TRANSITIONS: dict[SalesOrderStatus, set[SalesOrderStatus]] = {
    SalesOrderStatus.CONFIRMED: {
        SalesOrderStatus.DISPATCHED,
        SalesOrderStatus.COMPLETED,
        SalesOrderStatus.CANCELLED,
    },
    SalesOrderStatus.DISPATCHED: {SalesOrderStatus.COMPLETED},
    SalesOrderStatus.COMPLETED: set(),
    SalesOrderStatus.CANCELLED: set(),
}


async def generate_order_number(db: AsyncSession, *, year: int | None = None) -> str:
    """Generate sequential sales order number: SALE-{YEAR}-{5-DIGIT}."""
    yr = year or datetime.now(timezone.utc).year
    try:
        async with db.begin_nested():
            seq_val = (await db.execute(text("SELECT nextval('sales_order_seq')"))).scalar_one()
    except Exception:
        existing_count = (await db.execute(select(func.count()).select_from(SalesOrder))).scalar_one()
        seq_val = int(existing_count) + 1
    return f"SALE-{yr}-{int(seq_val):05d}"


async def create_sales_order(
    db: AsyncSession,
    *,
    actor: User,
    batch_id: uuid.UUID,
    buyer_name: str,
    quantity_kg: Decimal,
    selling_price_per_kg: Decimal,
    buyer_contact: str | None = None,
    sale_date: date | None = None,
    notes: str | None = None,
) -> SalesOrder:
    if quantity_kg <= Decimal("0"):
        raise ValidationError("quantity_kg must be greater than zero")
    if selling_price_per_kg < Decimal("0"):
        raise ValidationError("selling_price_per_kg cannot be negative")

    batch = (
        await db.execute(select(WarehouseBatch).where(WarehouseBatch.id == batch_id).with_for_update())
    ).scalar_one_or_none()
    if batch is None:
        raise NotFoundError("Warehouse batch not found")

    eff_date = sale_date or datetime.now(timezone.utc).date()
    order_number = await generate_order_number(db, year=eff_date.year)

    unit_cost = Decimal(batch.unit_cost or 0)
    total_revenue = (quantity_kg * selling_price_per_kg).quantize(Decimal("0.01"))
    total_cost = (quantity_kg * unit_cost).quantize(Decimal("0.01"))
    gross_profit = (total_revenue - total_cost).quantize(Decimal("0.01"))

    await batch_service.adjust_batch_stock(
        db,
        actor=actor,
        batch_id=batch.id,
        movement_type=StockMovementType.OUTBOUND,
        quantity_kg=quantity_kg,
        reason=f"Sales order {order_number} to {buyer_name}",
    )

    order = SalesOrder(
        order_number=order_number,
        batch_id=batch.id,
        warehouse_id=batch.warehouse_id,
        grain_type=batch.grain_type,
        quality_grade=batch.quality_grade,
        buyer_name=buyer_name,
        buyer_contact=buyer_contact,
        quantity_kg=quantity_kg,
        selling_price_per_kg=selling_price_per_kg,
        procurement_cost_per_kg=unit_cost,
        total_revenue=total_revenue,
        total_cost=total_cost,
        gross_profit=gross_profit,
        status=SalesOrderStatus.CONFIRMED,
        sale_date=eff_date,
        notes=notes,
        created_by=actor.id,
    )
    db.add(order)
    await db.flush()

    await audit_service.record(
        db,
        actor_id=actor.id,
        action="sales_order.create",
        entity_type="sales_order",
        entity_id=order.id,
        new_value={
            "order_number": order.order_number,
            "batch_id": str(batch.id),
            "quantity_kg": str(quantity_kg),
            "total_revenue": str(total_revenue),
            "gross_profit": str(gross_profit),
        },
    )
    await db.flush()
    await db.refresh(order)
    return order


async def update_sales_order_status(
    db: AsyncSession,
    *,
    actor: User,
    order_id: uuid.UUID,
    new_status: SalesOrderStatus,
    notes: str | None = None,
) -> SalesOrder:
    order = (
        await db.execute(select(SalesOrder).where(SalesOrder.id == order_id).with_for_update())
    ).scalar_one_or_none()
    if order is None:
        raise NotFoundError("Sales order not found")

    old_status = order.status
    allowed = _VALID_TRANSITIONS.get(old_status, set())
    if new_status not in allowed:
        raise InvalidStateTransitionError(
            f"Cannot transition sales order from {old_status.value} to {new_status.value}",
            details={"from": old_status.value, "to": new_status.value},
        )

    if new_status == SalesOrderStatus.CANCELLED:
        await batch_service.adjust_batch_stock(
            db,
            actor=actor,
            batch_id=order.batch_id,
            movement_type=StockMovementType.INBOUND,
            quantity_kg=Decimal(order.quantity_kg),
            reason=f"Sales order {order.order_number} cancelled",
        )

    order.status = new_status
    if notes is not None:
        order.notes = notes

    await audit_service.record(
        db,
        actor_id=actor.id,
        action="sales_order.status_update",
        entity_type="sales_order",
        entity_id=order.id,
        old_value={"status": old_status.value},
        new_value={"status": new_status.value},
    )
    await db.flush()
    await db.refresh(order)
    return order


async def list_sales_orders(
    db: AsyncSession,
    *,
    status: SalesOrderStatus | None = None,
    grain_type: str | None = None,
    warehouse_id: uuid.UUID | None = None,
    start_date: date | None = None,
    end_date: date | None = None,
    params: PageParams,
) -> tuple[list[SalesOrder], int]:
    base = select(SalesOrder)
    if status is not None:
        base = base.where(SalesOrder.status == status)
    if grain_type:
        base = base.where(SalesOrder.grain_type.ilike(grain_type.strip()))
    if warehouse_id is not None:
        base = base.where(SalesOrder.warehouse_id == warehouse_id)
    if start_date is not None:
        base = base.where(SalesOrder.sale_date >= start_date)
    if end_date is not None:
        base = base.where(SalesOrder.sale_date <= end_date)

    total = (
        await db.execute(select(func.count()).select_from(base.with_only_columns(SalesOrder.id).subquery()))
    ).scalar_one()
    rows = (
        await db.execute(
            base.order_by(SalesOrder.sale_date.desc(), SalesOrder.created_at.desc())
            .offset((params.page - 1) * params.page_size)
            .limit(params.page_size)
        )
    ).scalars().all()
    return list(rows), int(total)


async def get_sales_order(db: AsyncSession, *, order_id: uuid.UUID) -> SalesOrder:
    order = await db.get(SalesOrder, order_id)
    if order is None:
        raise NotFoundError("Sales order not found")
    return order


def _resolve_report_range(
    *,
    period: str,
    target_date: date | None,
    month: str | None,
    year: int | None,
    start_date: date | None,
    end_date: date | None,
) -> tuple[date, date]:
    if start_date is not None and end_date is not None:
        if end_date < start_date:
            raise ValidationError("end_date must be on or after start_date")
        return start_date, end_date

    today = target_date or datetime.now(timezone.utc).date()
    if period == "daily":
        return today, today
    if period == "annual":
        yr = year or today.year
        return date(yr, 1, 1), date(yr, 12, 31)
    # monthly (default)
    if month:
        yr_s, mo_s = month.split("-")
        yr, mo = int(yr_s), int(mo_s)
    else:
        yr, mo = year or today.year, today.month
    last_day = calendar.monthrange(yr, mo)[1]
    return date(yr, mo, 1), date(yr, mo, last_day)


def _margin_pct(profit: Decimal, revenue: Decimal) -> Decimal:
    if revenue <= Decimal("0"):
        return Decimal("0.00")
    return ((profit / revenue) * Decimal("100")).quantize(Decimal("0.01"))


async def get_sales_report(
    db: AsyncSession,
    *,
    period: str = "monthly",
    target_date: date | None = None,
    month: str | None = None,
    year: int | None = None,
    start_date: date | None = None,
    end_date: date | None = None,
    warehouse_id: uuid.UUID | None = None,
) -> dict:
    eff_start, eff_end = _resolve_report_range(
        period=period,
        target_date=target_date,
        month=month,
        year=year,
        start_date=start_date,
        end_date=end_date,
    )

    filters = [
        SalesOrder.status != SalesOrderStatus.CANCELLED,
        SalesOrder.sale_date >= eff_start,
        SalesOrder.sale_date <= eff_end,
    ]
    if warehouse_id is not None:
        filters.append(SalesOrder.warehouse_id == warehouse_id)

    summary_row = (
        await db.execute(
            select(
                func.count(SalesOrder.id),
                func.coalesce(func.sum(SalesOrder.quantity_kg), 0),
                func.coalesce(func.sum(SalesOrder.total_revenue), 0),
                func.coalesce(func.sum(SalesOrder.total_cost), 0),
                func.coalesce(func.sum(SalesOrder.gross_profit), 0),
            ).where(*filters)
        )
    ).one()

    total_rev = Decimal(summary_row[2]).quantize(Decimal("0.01"))
    total_cost = Decimal(summary_row[3]).quantize(Decimal("0.01"))
    gross_profit = Decimal(summary_row[4]).quantize(Decimal("0.01"))

    breakdown_rows = (
        await db.execute(
            select(
                SalesOrder.grain_type,
                SalesOrder.quality_grade,
                func.count(SalesOrder.id),
                func.coalesce(func.sum(SalesOrder.quantity_kg), 0),
                func.coalesce(func.sum(SalesOrder.total_revenue), 0),
                func.coalesce(func.sum(SalesOrder.total_cost), 0),
                func.coalesce(func.sum(SalesOrder.gross_profit), 0),
            )
            .where(*filters)
            .group_by(SalesOrder.grain_type, SalesOrder.quality_grade)
            .order_by(func.sum(SalesOrder.total_revenue).desc())
        )
    ).all()

    by_crop_grade = []
    for row in breakdown_rows:
        rev = Decimal(row[4]).quantize(Decimal("0.01"))
        prof = Decimal(row[6]).quantize(Decimal("0.01"))
        by_crop_grade.append(
            {
                "grain_type": row[0],
                "quality_grade": row[1].value if hasattr(row[1], "value") else str(row[1]),
                "order_count": int(row[2]),
                "quantity_kg": Decimal(row[3]).quantize(Decimal("0.01")),
                "total_revenue": rev,
                "total_cost": Decimal(row[5]).quantize(Decimal("0.01")),
                "gross_profit": prof,
                "profit_margin_pct": _margin_pct(prof, rev),
            }
        )

    if period == "annual":
        bucket_expr = func.to_char(SalesOrder.sale_date, "YYYY-MM")
    else:
        bucket_expr = func.to_char(SalesOrder.sale_date, "YYYY-MM-DD")

    trend_rows = (
        await db.execute(
            select(
                bucket_expr.label("bucket"),
                func.count(SalesOrder.id),
                func.coalesce(func.sum(SalesOrder.quantity_kg), 0),
                func.coalesce(func.sum(SalesOrder.total_revenue), 0),
                func.coalesce(func.sum(SalesOrder.gross_profit), 0),
            )
            .where(*filters)
            .group_by(bucket_expr)
            .order_by(bucket_expr.asc())
        )
    ).all()

    trend = [
        {
            "bucket": str(row[0]),
            "order_count": int(row[1]),
            "quantity_kg": Decimal(row[2]).quantize(Decimal("0.01")),
            "total_revenue": Decimal(row[3]).quantize(Decimal("0.01")),
            "gross_profit": Decimal(row[4]).quantize(Decimal("0.01")),
        }
        for row in trend_rows
    ]

    return {
        "period": period,
        "start_date": eff_start,
        "end_date": eff_end,
        "order_count": int(summary_row[0]),
        "total_quantity_kg": Decimal(summary_row[1]).quantize(Decimal("0.01")),
        "total_revenue": total_rev,
        "total_cost": total_cost,
        "gross_profit": gross_profit,
        "profit_margin_pct": _margin_pct(gross_profit, total_rev),
        "by_crop_grade": by_crop_grade,
        "trend": trend,
    }
