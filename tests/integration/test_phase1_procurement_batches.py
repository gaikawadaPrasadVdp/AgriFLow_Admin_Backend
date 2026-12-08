"""Integration tests for Phase 1: Procurement moisture/receipts (JSON+PDF) & Warehouse Batches."""
import uuid
from datetime import date
from decimal import Decimal

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import hash_password
from app.models.enums import GrainGrade, UserRole, UserStatus
from app.models.ledger import MarketRate
from app.models.user import FarmerProfile, User
from app.models.warehouse import Warehouse
from tests.utils import auth_headers

pytestmark = pytest.mark.asyncio


async def _seed_actors_and_warehouse(db: AsyncSession):
    suffix = uuid.uuid4().hex[:8]
    farmer = User(
        name="Raju Farmer",
        phone=f"91{uuid.uuid4().int % 10**8:08d}",
        password_hash=hash_password("Pass1234!"),
        role=UserRole.FARMER,
        status=UserStatus.ACTIVE,
    )
    other_farmer = User(
        name="Other Farmer",
        phone=f"92{uuid.uuid4().int % 10**8:08d}",
        password_hash=hash_password("Pass1234!"),
        role=UserRole.FARMER,
        status=UserStatus.ACTIVE,
    )
    manager = User(
        name="Field Manager",
        phone=f"93{uuid.uuid4().int % 10**8:08d}",
        password_hash=hash_password("Pass1234!"),
        role=UserRole.MANAGER,
        status=UserStatus.ACTIVE,
    )
    admin = User(
        name="Super Admin",
        phone=f"94{uuid.uuid4().int % 10**8:08d}",
        password_hash=hash_password("Pass1234!"),
        role=UserRole.SUPER_ADMIN,
        status=UserStatus.ACTIVE,
    )
    db.add_all([farmer, other_farmer, manager, admin])
    await db.flush()

    db.add(
        FarmerProfile(
            user_id=farmer.id,
            farmer_code=f"FARM-2026-{suffix[:5].upper()}",
            village="Kothapalli",
            district="Guntur",
        )
    )
    wh = Warehouse(
        name=f"Central Depot {suffix}",
        address="Plot 12, Market Yard",
        total_capacity_kg=Decimal("10000.00"),
        current_load_kg=Decimal("0.00"),
        manager_id=manager.id,
        is_active=True,
    )
    rate = MarketRate(
        crop_type="Rice",
        grade=GrainGrade.A,
        price_per_kg=Decimal("35.00"),
        effective_date=date.today(),
        set_by=admin.id,
    )
    db.add_all([wh, rate])
    await db.commit()
    return farmer, other_farmer, manager, admin, wh


async def test_procurement_creates_batch_moisture_and_pdf_receipt(
    client: AsyncClient, db_session: AsyncSession
):
    farmer, other_farmer, manager, _admin, wh = await _seed_actors_and_warehouse(db_session)

    # 1. Manager procures grain with moisture_percentage and storage_location
    resp = await client.post(
        "/api/v1/grain-sales/procure",
        headers=auth_headers(manager),
        json={
            "farmer_id": str(farmer.id),
            "grain_type": "Rice",
            "grade": "A",
            "raw_material_kg": "500.00",
            "good_material_kg": "480.00",
            "wastage_kg": "20.00",
            "warehouse_id": str(wh.id),
            "moisture_percentage": "12.50",
            "storage_location": "BAY-A1",
        },
    )
    assert resp.status_code == 201, resp.text
    sale_data = resp.json()["data"]
    sale_id = sale_data["id"]
    assert Decimal(sale_data["moisture_percentage"]) == Decimal("12.50")
    assert sale_data["receipt_number"].startswith("PROC-")

    # 2. Batch was auto-created for the warehouse
    batches_resp = await client.get(
        f"/api/v1/warehouses/{wh.id}/batches",
        headers=auth_headers(manager),
    )
    assert batches_resp.status_code == 200, batches_resp.text
    batches = batches_resp.json()["data"]
    assert len(batches) == 1
    batch = batches[0]
    assert batch["batch_number"].startswith("RICE-")
    assert Decimal(batch["quantity_kg"]) == Decimal("480.00")
    assert batch["storage_location"] == "BAY-A1"
    assert batch["grain_sale_id"] == sale_id

    # 3. Farmer fetches structured JSON receipt + PDF receipt
    rcpt_resp = await client.get(
        f"/api/v1/farmer/grain-sales/offers/{sale_id}/receipt",
        headers=auth_headers(farmer),
    )
    assert rcpt_resp.status_code == 200, rcpt_resp.text
    rcpt = rcpt_resp.json()["data"]
    assert rcpt["receipt_number"] == sale_data["receipt_number"]
    assert rcpt["batch_number"] == batch["batch_number"]
    assert Decimal(rcpt["moisture_percentage"]) == Decimal("12.50")
    assert Decimal(rcpt["total_amount"]) == Decimal("16800.00")

    pdf_resp = await client.get(
        f"/api/v1/farmer/grain-sales/offers/{sale_id}/receipt/pdf",
        headers=auth_headers(farmer),
    )
    assert pdf_resp.status_code == 200
    assert pdf_resp.headers["content-type"] == "application/pdf"
    assert pdf_resp.content.startswith(b"%PDF-")

    # 4. Another farmer cannot read this receipt (IDOR protection)
    idor_resp = await client.get(
        f"/api/v1/farmer/grain-sales/offers/{sale_id}/receipt",
        headers=auth_headers(other_farmer),
    )
    assert idor_resp.status_code == 404


async def test_warehouse_batch_adjustments_movements_and_low_stock(
    client: AsyncClient, db_session: AsyncSession
):
    _farmer, _other, manager, _admin, wh = await _seed_actors_and_warehouse(db_session)

    # Create manual batch
    create_resp = await client.post(
        f"/api/v1/warehouses/{wh.id}/batches",
        headers=auth_headers(manager),
        json={
            "grain_type": "Wheat",
            "quality_grade": "A",
            "quantity_kg": "200.00",
            "unit_cost": "30.00",
            "storage_location": "BIN-04",
            "low_stock_threshold_kg": "50.00",
            "reason": "Opening stock",
        },
    )
    assert create_resp.status_code == 201, create_resp.text
    batch = create_resp.json()["data"]
    batch_id = batch["id"]
    assert batch["batch_number"].startswith("WHEAT-")
    assert Decimal(batch["valuation"]) == Decimal("6000.00")

    # Outbound 160 kg -> remaining 40 kg (below threshold 50 kg)
    adj_resp = await client.post(
        f"/api/v1/warehouses/batches/{batch_id}/adjust",
        headers=auth_headers(manager),
        json={
            "movement_type": "outbound",
            "quantity_kg": "160.00",
            "reason": "Dispatched to buyer",
        },
    )
    assert adj_resp.status_code == 200, adj_resp.text
    updated = adj_resp.json()["data"]
    assert Decimal(updated["quantity_kg"]) == Decimal("40.00")
    assert Decimal(updated["valuation"]) == Decimal("1200.00")

    # Low-stock endpoint includes this batch
    low_resp = await client.get(
        f"/api/v1/warehouses/low-stock?warehouse_id={wh.id}",
        headers=auth_headers(manager),
    )
    assert low_resp.status_code == 200
    assert any(b["id"] == batch_id for b in low_resp.json()["data"])

    # Over-outbound fails with 422
    over_resp = await client.post(
        f"/api/v1/warehouses/batches/{batch_id}/adjust",
        headers=auth_headers(manager),
        json={
            "movement_type": "outbound",
            "quantity_kg": "100.00",
            "reason": "Should fail",
        },
    )
    assert over_resp.status_code == 422

    # Movement audit log has inbound + outbound
    mov_resp = await client.get(
        f"/api/v1/warehouses/batches/{batch_id}/movements",
        headers=auth_headers(manager),
    )
    assert mov_resp.status_code == 200
    movements = mov_resp.json()["data"]
    assert len(movements) == 2
    assert {m["movement_type"] for m in movements} == {"inbound", "outbound"}
