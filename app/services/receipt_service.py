"""Digital procurement receipt generation (JSON + PDF) (Tech Spec §4.5)."""
import uuid
from datetime import datetime, timezone
from decimal import Decimal

from fpdf import FPDF
from fpdf.enums import XPos, YPos
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import NotFoundError
from app.models.enums import GrainSaleStatus, UserRole
from app.models.grain import CropInspection, GrainSale
from app.models.user import FarmerProfile, User
from app.models.warehouse import WarehouseBatch
from app.services import region_scope


async def generate_receipt_number(db: AsyncSession, *, year: int | None = None) -> str:
    """Generate sequential procurement receipt number: PROC-{YEAR}-{5-DIGIT}."""
    yr = year or datetime.now(timezone.utc).year
    try:
        async with db.begin_nested():
            seq_val = (await db.execute(text("SELECT nextval('proc_receipt_seq')"))).scalar_one()
    except Exception:
        existing_count = (
            await db.execute(
                select(func.count()).select_from(GrainSale).where(GrainSale.receipt_number.is_not(None))
            )
        ).scalar_one()
        seq_val = int(existing_count) + 1
    return f"PROC-{yr}-{int(seq_val):05d}"


async def ensure_receipt_number(db: AsyncSession, sale: GrainSale) -> str:
    if not sale.receipt_number:
        sale.receipt_number = await generate_receipt_number(db)
        await db.flush()
    return sale.receipt_number


async def build_procurement_receipt_data(
    db: AsyncSession, *, actor: User, sale_id: uuid.UUID
) -> dict:
    sale = await db.get(GrainSale, sale_id)
    if sale is None:
        raise NotFoundError("Grain sale not found")

    if actor.role == UserRole.FARMER:
        if sale.farmer_id != actor.id:
            raise NotFoundError("Grain sale not found")
    elif actor.role == UserRole.MANAGER:
        await region_scope.ensure_farmer_in_actor_region(db, actor=actor, farmer_id=sale.farmer_id)

    farmer = await db.get(User, sale.farmer_id)
    profile = (
        await db.execute(select(FarmerProfile).where(FarmerProfile.user_id == sale.farmer_id))
    ).scalar_one_or_none()
    inspection = (
        await db.execute(
            select(CropInspection)
            .where(CropInspection.grain_sale_id == sale.id)
            .order_by(CropInspection.created_at.desc())
            .limit(1)
        )
    ).scalar_one_or_none()
    batch = (
        await db.execute(
            select(WarehouseBatch)
            .where(WarehouseBatch.grain_sale_id == sale.id)
            .order_by(WarehouseBatch.created_at.desc())
            .limit(1)
        )
    ).scalar_one_or_none()

    receipt_number = sale.receipt_number
    if not receipt_number and sale.status in (
        GrainSaleStatus.RECEIVED,
        GrainSaleStatus.APPROVED,
        GrainSaleStatus.PAID,
    ):
        receipt_number = await ensure_receipt_number(db, sale)

    moisture = (
        sale.moisture_percentage
        if sale.moisture_percentage is not None
        else (inspection.moisture_percentage if inspection is not None else None)
    )

    return {
        "receipt_number": receipt_number or f"DRAFT-{str(sale.id)[:8].upper()}",
        "sale_id": sale.id,
        "issued_at": sale.updated_at or sale.created_at,
        "status": sale.status.value,
        "farmer_id": sale.farmer_id,
        "farmer_code": profile.farmer_code if profile else None,
        "farmer_name": farmer.name if farmer else "Unknown",
        "farmer_phone": farmer.phone if farmer else "",
        "village": profile.village if profile else None,
        "district": profile.district if profile else None,
        "grain_type": sale.grain_type,
        "grade": sale.grade.value,
        "raw_material_kg": Decimal(sale.raw_material_kg or 0),
        "wastage_kg": Decimal(sale.wastage_kg or 0),
        "good_material_kg": Decimal(sale.good_material_kg or 0),
        "moisture_percentage": Decimal(moisture) if moisture is not None else None,
        "price_per_kg": Decimal(sale.price_per_kg) if sale.price_per_kg is not None else None,
        "total_amount": Decimal(sale.total_amount or 0),
        "batch_number": batch.batch_number if batch else None,
        "notes": sale.notes,
    }


def _safe_text(val: object) -> str:
    return str(val or "-").encode("latin-1", errors="replace").decode("latin-1")


def render_procurement_receipt_pdf(receipt: dict) -> bytes:
    """Render an A4 PDF procurement receipt using pure-Python fpdf2."""
    pdf = FPDF(orientation="P", unit="mm", format="A4")
    pdf.set_auto_page_break(auto=True, margin=15)
    pdf.add_page()

    # Header band
    pdf.set_fill_color(22, 101, 52)  # Primary Green #166534
    pdf.rect(0, 0, 210, 28, style="F")
    pdf.set_text_color(255, 255, 255)
    pdf.set_font("Helvetica", "B", 18)
    pdf.set_xy(14, 7)
    pdf.cell(120, 8, "AgriFlow ERP", new_x=XPos.RIGHT, new_y=YPos.TOP)
    pdf.set_font("Helvetica", "", 10)
    pdf.set_xy(14, 16)
    pdf.cell(120, 6, "Digital Grain Procurement Receipt", new_x=XPos.RIGHT, new_y=YPos.TOP)

    pdf.set_xy(135, 8)
    pdf.set_font("Helvetica", "B", 11)
    pdf.cell(61, 6, _safe_text(receipt["receipt_number"]), align="R", new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    pdf.set_xy(135, 15)
    pdf.set_font("Helvetica", "", 9)
    issued = receipt["issued_at"]
    issued_str = issued.strftime("%Y-%m-%d %H:%M UTC") if hasattr(issued, "strftime") else str(issued)
    pdf.cell(61, 6, _safe_text(f"Issued: {issued_str}"), align="R", new_x=XPos.LMARGIN, new_y=YPos.NEXT)

    pdf.set_text_color(15, 23, 42)
    pdf.set_y(36)

    def section_heading(title: str) -> None:
        pdf.set_fill_color(241, 245, 249)
        pdf.set_font("Helvetica", "B", 11)
        pdf.cell(0, 8, f"  {_safe_text(title)}", fill=True, new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        pdf.ln(2)

    def kv_row(label: str, value: str) -> None:
        pdf.set_font("Helvetica", "B", 10)
        pdf.cell(62, 7, _safe_text(label), border="B")
        pdf.set_font("Helvetica", "", 10)
        pdf.cell(0, 7, _safe_text(value), border="B", new_x=XPos.LMARGIN, new_y=YPos.NEXT)

    section_heading("Farmer Details")
    kv_row("Farmer ID", receipt.get("farmer_code") or str(receipt["farmer_id"]))
    kv_row("Farmer Name", receipt["farmer_name"])
    kv_row("Mobile Number", receipt["farmer_phone"])
    location_parts = [p for p in (receipt.get("village"), receipt.get("district")) if p]
    if location_parts:
        kv_row("Location", ", ".join(location_parts))
    pdf.ln(5)

    section_heading("Procurement & Quality Details")
    kv_row("Grain / Crop Type", receipt["grain_type"])
    kv_row("Quality Grade", f"Grade {receipt['grade']}")
    kv_row("Status", str(receipt["status"]).upper())
    kv_row("Gross Weight (kg)", f"{receipt['raw_material_kg']:.2f} kg")
    kv_row("Waste / Winnowing (kg)", f"{receipt['wastage_kg']:.2f} kg")
    kv_row("Accepted Weight (kg)", f"{receipt['good_material_kg']:.2f} kg")
    moisture = receipt.get("moisture_percentage")
    kv_row("Moisture (%)", f"{moisture:.2f}%" if moisture is not None else "Not recorded")
    if receipt.get("batch_number"):
        kv_row("Warehouse Batch", str(receipt["batch_number"]))
    pdf.ln(5)

    section_heading("Valuation Summary")
    rate = receipt.get("price_per_kg")
    kv_row("Procurement Rate", f"Rs. {rate:.2f} / kg" if rate is not None else "Pending rate")
    kv_row("Total Payout", f"Rs. {receipt['total_amount']:.2f}")

    if receipt.get("notes"):
        pdf.ln(5)
        section_heading("Inspection Notes")
        pdf.set_font("Helvetica", "", 10)
        pdf.multi_cell(0, 6, _safe_text(receipt["notes"]))

    pdf.set_y(-22)
    pdf.set_font("Helvetica", "I", 8)
    pdf.set_text_color(100, 116, 139)
    pdf.cell(
        0,
        6,
        _safe_text(f"System-generated receipt | Sale ID: {receipt['sale_id']}"),
        align="C",
    )

    out = pdf.output()
    return bytes(out) if isinstance(out, (bytearray, memoryview)) else out
