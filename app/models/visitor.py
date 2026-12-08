"""Visitor Management model (Tech Spec §6.3)."""
import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Index, String, Text
from sqlalchemy import Enum as SAEnum
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.models.enums import VisitorPurpose, VisitorStatus
from app.models.mixins import TimestampMixin, UUIDPKMixin


class Visitor(Base, UUIDPKMixin, TimestampMixin):
    """Structured log of external visitors and scheduled appointments."""

    __tablename__ = "visitors"
    __table_args__ = (
        Index("ix_visitors_visit_datetime", "visit_datetime"),
        Index("ix_visitors_status_dt", "status", "visit_datetime"),
    )

    visitor_name: Mapped[str] = mapped_column(String(160), nullable=False)
    contact_number: Mapped[str] = mapped_column(String(20), nullable=False)
    purpose: Mapped[VisitorPurpose] = mapped_column(
        SAEnum(
            VisitorPurpose,
            name="visitor_purpose",
            native_enum=False,
            values_callable=lambda e: [i.value for i in e],
        ),
        default=VisitorPurpose.OTHER,
        nullable=False,
    )
    visit_datetime: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    assigned_manager_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )
    warehouse_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("warehouses.id", ondelete="SET NULL"), nullable=True, index=True
    )
    status: Mapped[VisitorStatus] = mapped_column(
        SAEnum(
            VisitorStatus,
            name="visitor_status",
            native_enum=False,
            values_callable=lambda e: [i.value for i in e],
        ),
        default=VisitorStatus.SCHEDULED,
        nullable=False,
    )
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
