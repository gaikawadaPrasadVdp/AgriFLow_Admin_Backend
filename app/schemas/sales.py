import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated

from pydantic import BaseModel, Field, StringConstraints

from app.models.enums import GrainGrade, SalesOrderStatus
from app.schemas.common import ORMBase

BuyerName = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=2, max_length=160),
]


class SalesOrderCreate(BaseModel):
    batch_id: uuid.UUID
    buyer_name: BuyerName
    buyer_contact: str | None = Field(default=None, max_length=40)
    quantity_kg: Decimal = Field(gt=0, max_digits=14, decimal_places=2)
    selling_price_per_kg: Decimal = Field(ge=0, max_digits=14, decimal_places=2)
    sale_date: date | None = None
    notes: str | None = None


class SalesOrderStatusUpdate(BaseModel):
    status: SalesOrderStatus
    notes: str | None = None


class SalesOrderPublic(ORMBase):
    id: uuid.UUID
    order_number: str
    batch_id: uuid.UUID
    warehouse_id: uuid.UUID
    grain_type: str
    quality_grade: GrainGrade
    buyer_name: str
    buyer_contact: str | None = None
    quantity_kg: Decimal
    selling_price_per_kg: Decimal
    procurement_cost_per_kg: Decimal
    total_revenue: Decimal
    total_cost: Decimal
    gross_profit: Decimal
    status: SalesOrderStatus
    sale_date: date
    notes: str | None = None
    created_by: uuid.UUID | None = None
    created_at: datetime
    updated_at: datetime


class SalesBreakdownItem(BaseModel):
    grain_type: str
    quality_grade: str
    order_count: int
    quantity_kg: Decimal
    total_revenue: Decimal
    total_cost: Decimal
    gross_profit: Decimal
    profit_margin_pct: Decimal


class SalesTrendPoint(BaseModel):
    bucket: str
    order_count: int
    quantity_kg: Decimal
    total_revenue: Decimal
    gross_profit: Decimal


class SalesReportResponse(BaseModel):
    period: str
    start_date: date
    end_date: date
    order_count: int
    total_quantity_kg: Decimal
    total_revenue: Decimal
    total_cost: Decimal
    gross_profit: Decimal
    profit_margin_pct: Decimal
    by_crop_grade: list[SalesBreakdownItem]
    trend: list[SalesTrendPoint]
