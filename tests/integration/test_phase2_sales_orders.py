"""Integration tests for Phase 2: Sales Orders & Profit Analytics."""
import uuid
from datetime import date
from decimal import Decimal

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import hash_password
from app.models.enums import UserRole, UserStatus
from app.models.user import User
from app.models.warehouse import Warehouse
from tests.utils import auth_headers

pytestmark = pytest.mark.asyncio


async def _seed_sales_actors(db: AsyncSession):
    suffix = uuid.uuid4().hex[:8]
    farmer = User(
        name="Sales Farmer",
        phone=f"81{uuid.uuid4().int % 10**8:08d}",
        password_hash=hash_password("Pass1234!"),
        role=UserRole.FARMER,
        status=UserStatus.ACTIVE,
    )
    manager = User(
        name="Sales Manager",
        phone=f"82{uuid.uuid4().int % 10**8:08d}",
        password_hash=hash_password("Pass1234!"),
        role=UserRole.MANAGER,
        status=UserStatus.ACTIVE,
    )
    admin = User(
        name="Sales Admin",
        phone=f"83{uuid.uuid4().int % 10**8:08d}",
        password_hash=hash_password("Pass1234!"),
        role=UserRole.SUPER_ADMIN,
        status=UserStatus.ACTIVE,
    )
    db.add_all([farmer, manager, admin])
    await db.flush()

    wh = Warehouse(
        name=f"Sales Hub {suffix}",
        address="Plot 99, Agri Yard",
        total_capacity_kg=Decimal("10000.00"),
        current_load_kg=Decimal("0.00"),
        manager_id=manager.id,
        is_active=True,
    )
    db.add(wh)
    await db.commit()
    return farmer, manager, admin, wh


async def test_sales_order_lifecycle_stock_sync_and_profit_report(
    client: AsyncClient, db_session: AsyncSession
):
    farmer, manager, admin, wh = await _seed_sales_actors(db_session)

    # 1. Create a batch (500 kg Rice @ 35/kg)
    batch_resp = await client.post(
        f"/api/v1/warehouses/{wh.id}/batches",
        headers=auth_headers(admin),
        json={
            "grain_type": "Rice",
            "quality_grade": "A",
            "quantity_kg": "500.00",
            "unit_cost": "35.00",
            "storage_location": "BAY-S1",
        },
    )
    assert batch_resp.status_code == 201, batch_resp.text
    batch_id = batch_resp.json()["data"]["id"]

    # 2. Manager and Farmer are denied access to /sales
    for actor in (farmer, manager):
        denied = await client.get("/api/v1/sales", headers=auth_headers(actor))
        assert denied.status_code == 403

    # 3. Admin creates a sales order for 200 kg @ 45/kg -> revenue 9000, cost 7000, profit 2000
    today = date.today().isoformat()
    sale_resp = await client.post(
        "/api/v1/sales",
        headers=auth_headers(admin),
        json={
            "batch_id": batch_id,
            "buyer_name": "Sunrise Mills Pvt Ltd",
            "buyer_contact": "9876543210",
            "quantity_kg": "200.00",
            "selling_price_per_kg": "45.00",
            "sale_date": today,
        },
    )
    assert sale_resp.status_code == 201, sale_resp.text
    order = sale_resp.json()["data"]
    order_id = order["id"]
    assert order["order_number"].startswith("SALE-")
    assert Decimal(order["total_revenue"]) == Decimal("9000.00")
    assert Decimal(order["total_cost"]) == Decimal("7000.00")
    assert Decimal(order["gross_profit"]) == Decimal("2000.00")
    assert order["status"] == "confirmed"

    # Batch stock reduced to 300 kg
    batch_check = await client.get(
        f"/api/v1/warehouses/batches/{batch_id}", headers=auth_headers(admin)
    )
    assert Decimal(batch_check.json()["data"]["quantity_kg"]) == Decimal("300.00")

    # 4. Create a second order (100 kg @ 50/kg) and cancel it -> stock restored
    cancel_order_resp = await client.post(
        "/api/v1/sales",
        headers=auth_headers(admin),
        json={
            "batch_id": batch_id,
            "buyer_name": "Temp Buyer",
            "quantity_kg": "100.00",
            "selling_price_per_kg": "50.00",
            "sale_date": today,
        },
    )
    assert cancel_order_resp.status_code == 201
    cancel_id = cancel_order_resp.json()["data"]["id"]

    cancel_resp = await client.patch(
        f"/api/v1/sales/{cancel_id}/status",
        headers=auth_headers(admin),
        json={"status": "cancelled", "notes": "Buyer backed out"},
    )
    assert cancel_resp.status_code == 200
    assert cancel_resp.json()["data"]["status"] == "cancelled"

    # Stock is back to 300 kg
    batch_after_cancel = await client.get(
        f"/api/v1/warehouses/batches/{batch_id}", headers=auth_headers(admin)
    )
    assert Decimal(batch_after_cancel.json()["data"]["quantity_kg"]) == Decimal("300.00")

    # 5. Complete the first order
    comp_resp = await client.patch(
        f"/api/v1/sales/{order_id}/status",
        headers=auth_headers(admin),
        json={"status": "completed"},
    )
    assert comp_resp.status_code == 200
    assert comp_resp.json()["data"]["status"] == "completed"

    # 6. Profit report (daily, scoped to this warehouse) excludes cancelled order
    rep_resp = await client.get(
        f"/api/v1/sales/reports/summary?period=daily&target_date={today}&warehouse_id={wh.id}",
        headers=auth_headers(admin),
    )
    assert rep_resp.status_code == 200, rep_resp.text
    rep = rep_resp.json()["data"]
    assert rep["order_count"] == 1
    assert Decimal(rep["total_quantity_kg"]) == Decimal("200.00")
    assert Decimal(rep["total_revenue"]) == Decimal("9000.00")
    assert Decimal(rep["total_cost"]) == Decimal("7000.00")
    assert Decimal(rep["gross_profit"]) == Decimal("2000.00")
    assert Decimal(rep["profit_margin_pct"]) == Decimal("22.22")
    assert len(rep["by_crop_grade"]) == 1
    assert rep["by_crop_grade"][0]["grain_type"] == "Rice"
    assert len(rep["trend"]) == 1
