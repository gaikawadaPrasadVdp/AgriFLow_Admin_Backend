import uuid
from datetime import date, datetime
from typing import Annotated

from pydantic import BaseModel, Field, StringConstraints

from app.models.enums import VisitorPurpose, VisitorStatus
from app.schemas.common import ORMBase

VisitorName = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=2, max_length=160),
]
ContactNumber = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=6, max_length=20),
]


class VisitorCreate(BaseModel):
    visitor_name: VisitorName
    contact_number: ContactNumber
    purpose: VisitorPurpose = VisitorPurpose.OTHER
    visit_datetime: datetime
    assigned_manager_id: uuid.UUID | None = None
    warehouse_id: uuid.UUID | None = None
    notes: str | None = Field(default=None, max_length=1000)


class VisitorUpdate(BaseModel):
    status: VisitorStatus | None = None
    visit_datetime: datetime | None = None
    assigned_manager_id: uuid.UUID | None = None
    notes: str | None = Field(default=None, max_length=1000)


class VisitorPublic(ORMBase):
    id: uuid.UUID
    visitor_name: str
    contact_number: str
    purpose: VisitorPurpose
    visit_datetime: datetime
    assigned_manager_id: uuid.UUID | None = None
    warehouse_id: uuid.UUID | None = None
    status: VisitorStatus
    notes: str | None = None
    created_by: uuid.UUID | None = None
    created_at: datetime
    updated_at: datetime


class VisitorAnalyticsResponse(BaseModel):
    date: date
    today_count: int
    month_count: int
    total_count: int
    by_purpose: dict[str, int]
    by_status: dict[str, int]
