"""Integration tests for Phase 3: Visitor Management & Admin-only Farmer Creation."""
import uuid
from datetime import datetime, timezone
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


async def _seed_actors(db: AsyncSession):
    suffix = uuid.uuid4().hex[:8]
    farmer = User(
        name="Existing Farmer",
        phone=f"71{uuid.uuid4().int % 10**8:08d}",
        password_hash=hash_password("Pass1234!"),
        role=UserRole.FARMER,
        status=UserStatus.ACTIVE,
    )
    manager = User(
        name="Depot Manager",
        phone=f"72{uuid.uuid4().int % 10**8:08d}",
        password_hash=hash_password("Pass1234!"),
        role=UserRole.MANAGER,
        status=UserStatus.ACTIVE,
    )
    admin = User(
        name="Super Admin",
        phone=f"73{uuid.uuid4().int % 10**8:08d}",
        password_hash=hash_password("Pass1234!"),
        role=UserRole.SUPER_ADMIN,
        status=UserStatus.ACTIVE,
    )
    db.add_all([farmer, manager, admin])
    await db.flush()

    wh = Warehouse(
        name=f"Visitor Hub {suffix}",
        address="Gate 1, Market Yard",
        total_capacity_kg=Decimal("5000.00"),
        current_load_kg=Decimal("0.00"),
        manager_id=manager.id,
        is_active=True,
    )
    db.add(wh)
    await db.commit()
    return farmer, manager, admin, wh


async def test_public_registration_removed_and_only_admin_creates_farmer(
    client: AsyncClient, db_session: AsyncSession
):
    farmer, manager, admin, _wh = await _seed_actors(db_session)

    # 1. Public registration endpoint is removed
    reg_resp = await client.post(
        "/api/v1/auth/register",
        json={"name": "Self Reg", "phone": "9990001234", "password": "Password123!"},
    )
    assert reg_resp.status_code == 404

    payload = {
        "name": "Admin Created Farmer",
        "phone": f"74{uuid.uuid4().int % 10**8:08d}",
        "password": "Password123!",
    }
    # 2. Farmer & Manager cannot create new farmers
    assert (
        await client.post("/api/v1/farmers", headers=auth_headers(farmer), json=payload)
    ).status_code == 403
    assert (
        await client.post("/api/v1/farmers", headers=auth_headers(manager), json=payload)
    ).status_code == 403

    # 3. Super Admin can create a new farmer
    ok_resp = await client.post("/api/v1/farmers", headers=auth_headers(admin), json=payload)
    assert ok_resp.status_code == 201, ok_resp.text
    assert ok_resp.json()["data"]["name"] == "Admin Created Farmer"
    assert ok_resp.json()["data"]["status"] == "active"


async def test_visitor_lifecycle_and_analytics(
    client: AsyncClient, db_session: AsyncSession
):
    farmer, manager, _admin, wh = await _seed_actors(db_session)

    # Farmer cannot access visitor endpoints
    assert (
        await client.get("/api/v1/visitors", headers=auth_headers(farmer))
    ).status_code == 403
    assert (
        await client.get("/api/v1/visitors/analytics", headers=auth_headers(farmer))
    ).status_code == 403

    now_iso = datetime.now(timezone.utc).isoformat()
    create_resp = await client.post(
        "/api/v1/visitors",
        headers=auth_headers(manager),
        json={
            "visitor_name": "Dr. Rao Agronomist",
            "contact_number": "9848012345",
            "purpose": "procurement_inspection",
            "visit_datetime": now_iso,
            "warehouse_id": str(wh.id),
            "notes": "Quarterly quality audit",
        },
    )
    assert create_resp.status_code == 201, create_resp.text
    visitor = create_resp.json()["data"]
    visitor_id = visitor["id"]
    assert visitor["status"] == "scheduled"
    assert visitor["assigned_manager_id"] == str(manager.id)

    # Check-in -> Completed
    ci_resp = await client.patch(
        f"/api/v1/visitors/{visitor_id}",
        headers=auth_headers(manager),
        json={"status": "checked_in"},
    )
    assert ci_resp.status_code == 200
    assert ci_resp.json()["data"]["status"] == "checked_in"

    comp_resp = await client.patch(
        f"/api/v1/visitors/{visitor_id}",
        headers=auth_headers(manager),
        json={"status": "completed"},
    )
    assert comp_resp.status_code == 200
    assert comp_resp.json()["data"]["status"] == "completed"

    # Invalid transition from completed -> scheduled returns 422
    bad_resp = await client.patch(
        f"/api/v1/visitors/{visitor_id}",
        headers=auth_headers(manager),
        json={"status": "scheduled"},
    )
    assert bad_resp.status_code == 422

    # Analytics scoped to warehouse
    ana_resp = await client.get(
        f"/api/v1/visitors/analytics?warehouse_id={wh.id}",
        headers=auth_headers(manager),
    )
    assert ana_resp.status_code == 200, ana_resp.text
    ana = ana_resp.json()["data"]
    assert ana["today_count"] == 1
    assert ana["month_count"] == 1
    assert ana["total_count"] == 1
    assert ana["by_purpose"]["procurement_inspection"] == 1
    assert ana["by_status"]["completed"] == 1
