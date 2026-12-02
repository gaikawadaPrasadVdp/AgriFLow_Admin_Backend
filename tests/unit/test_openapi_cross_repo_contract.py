"""Phase 6: Cross-repository OpenAPI contract verification.

Verifies that every endpoint used by agriflow-admin-web and farmer_web exists
in FastAPI's generated OpenAPI schema with matching HTTP methods.
"""
from app.main import app


def _openapi_routes() -> set[tuple[str, str]]:
    spec = app.openapi()
    routes: set[tuple[str, str]] = set()
    for path, methods in spec["paths"].items():
        for method in methods:
            if method.lower() in {"get", "post", "put", "patch", "delete"}:
                routes.add((method.upper(), path))
    return routes


def test_admin_web_endpoints_exist_in_backend_openapi():
    routes = _openapi_routes()
    expected = [
        ("POST", "/api/v1/auth/login"),
        ("POST", "/api/v1/auth/register"),
        ("POST", "/api/v1/auth/refresh"),
        ("POST", "/api/v1/auth/logout"),
        ("POST", "/api/v1/auth/change-password"),
        ("POST", "/api/v1/auth/send-otp"),
        ("POST", "/api/v1/auth/verify-otp"),
        ("POST", "/api/v1/auth/forgot-password/send-otp"),
        ("POST", "/api/v1/auth/forgot-password/reset"),
        ("GET", "/api/v1/users/me"),
        ("PATCH", "/api/v1/users/me"),
        ("GET", "/api/v1/admin/dashboard"),
        ("GET", "/api/v1/admin/reports/monthly"),
        ("GET", "/api/v1/admin/audit-logs"),
        ("GET", "/api/v1/managers"),
        ("POST", "/api/v1/managers"),
        ("PATCH", "/api/v1/managers/{manager_id}"),
        ("PATCH", "/api/v1/managers/{manager_id}/status"),
        ("POST", "/api/v1/managers/{manager_id}/reset-password"),
        ("GET", "/api/v1/farmers"),
        ("POST", "/api/v1/farmers"),
        ("GET", "/api/v1/farmers/{farmer_id}"),
        ("PATCH", "/api/v1/farmers/{farmer_id}"),
        ("GET", "/api/v1/farmers/{farmer_id}/documents"),
        ("POST", "/api/v1/farmers/{farmer_id}/documents"),
        ("PATCH", "/api/v1/farmers/{farmer_id}/approval"),
        ("GET", "/api/v1/farmers/{farmer_id}/bank-details"),
        ("GET", "/api/v1/farmers/bank-change-requests"),
        ("PATCH", "/api/v1/farmers/bank-change-requests/{request_id}"),
        ("GET", "/api/v1/crops"),
        ("POST", "/api/v1/crops"),
        ("GET", "/api/v1/crops/active"),
        ("GET", "/api/v1/farm-visits"),
        ("POST", "/api/v1/farm-visits"),
        ("PATCH", "/api/v1/farm-visits/{visit_id}/schedule"),
        ("PATCH", "/api/v1/farm-visits/{visit_id}/complete"),
        ("POST", "/api/v1/farm-visits/reminders"),
        ("GET", "/api/v1/seeds"),
        ("POST", "/api/v1/seeds"),
        ("PATCH", "/api/v1/seeds/{seed_id}"),
        ("DELETE", "/api/v1/seeds/{seed_id}"),
        ("GET", "/api/v1/seeds/{seed_id}/warehouses"),
        ("GET", "/api/v1/seed-purchases"),
        ("PATCH", "/api/v1/seed-purchases/{purchase_id}/status"),
        ("GET", "/api/v1/warehouses"),
        ("POST", "/api/v1/warehouses"),
        ("POST", "/api/v1/warehouses/{warehouse_id}/inventory"),
        ("GET", "/api/v1/warehouses/{warehouse_id}/slots"),
        ("GET", "/api/v1/warehouse-slots"),
        ("POST", "/api/v1/warehouse-slots"),
        ("PATCH", "/api/v1/warehouse-slots/{slot_id}"),
        ("GET", "/api/v1/bookings"),
        ("PATCH", "/api/v1/bookings/{booking_id}/status"),
        ("POST", "/api/v1/bookings/{booking_id}/inspect"),
        ("GET", "/api/v1/grain-sales"),
        ("POST", "/api/v1/grain-sales/procure"),
        ("PATCH", "/api/v1/grain-sales/{sale_id}/review"),
        ("PATCH", "/api/v1/grain-sales/{sale_id}/pay"),
        ("PATCH", "/api/v1/grain-sales/{sale_id}/yield"),
        ("GET", "/api/v1/transactions"),
        ("PATCH", "/api/v1/transactions/{transaction_id}/pay"),
        ("GET", "/api/v1/market-rates"),
        ("POST", "/api/v1/market-rates"),
        ("POST", "/api/v1/market-rates/bulk"),
        ("GET", "/api/v1/notifications"),
        ("PATCH", "/api/v1/notifications/{notification_id}/read"),
        ("PATCH", "/api/v1/notifications/read-all"),
        ("POST", "/api/v1/uploads"),
        ("POST", "/api/v1/uploads/presign"),
    ]
    missing = [ep for ep in expected if ep not in routes]
    assert not missing, f"Admin Web endpoints missing from backend OpenAPI: {missing}"


def test_farmer_web_endpoints_exist_in_backend_openapi():
    routes = _openapi_routes()
    expected = [
        ("POST", "/api/v1/farmer/auth/login"),
        ("POST", "/api/v1/farmer/auth/refresh"),
        ("POST", "/api/v1/farmer/auth/logout"),
        ("GET", "/api/v1/farmer/dashboard"),
        ("GET", "/api/v1/farmer/profile"),
        ("PATCH", "/api/v1/farmer/profile"),
        ("POST", "/api/v1/farmer/profile/bank-request"),
        ("GET", "/api/v1/farmer/profile/bank-requests"),
        ("POST", "/api/v1/farmer/documents/upload"),
        ("GET", "/api/v1/farmer/documents"),
        ("GET", "/api/v1/farmer/crops"),
        ("POST", "/api/v1/farmer/crops"),
        ("PATCH", "/api/v1/farmer/crops/{crop_id}"),
        ("DELETE", "/api/v1/farmer/crops/{crop_id}"),
        ("GET", "/api/v1/farmer/crops/visits"),
        ("GET", "/api/v1/farmer/crops/{crop_id}/inspections"),
        ("POST", "/api/v1/farmer/crops/{crop_id}/scan"),
        ("GET", "/api/v1/farmer/seeds"),
        ("GET", "/api/v1/farmer/seeds/{seed_id}"),
        ("POST", "/api/v1/farmer/seeds/purchase"),
        ("GET", "/api/v1/farmer/seeds/purchases"),
        ("GET", "/api/v1/farmer/warehouses"),
        ("GET", "/api/v1/farmer/warehouses/{warehouse_id}"),
        ("GET", "/api/v1/farmer/warehouses/{warehouse_id}/slots"),
        ("POST", "/api/v1/farmer/grain-sales/book-slot"),
        ("GET", "/api/v1/farmer/grain-sales/bookings"),
        ("DELETE", "/api/v1/farmer/grain-sales/bookings/{booking_id}"),
        ("GET", "/api/v1/farmer/grain-sales/offers"),
        ("POST", "/api/v1/farmer/grain-sales/offers"),
        ("GET", "/api/v1/farmer/grain-sales/offers/{sale_id}"),
        ("DELETE", "/api/v1/farmer/grain-sales/offers/{sale_id}"),
        ("GET", "/api/v1/farmer/grain-sales/yield-estimate"),
        ("GET", "/api/v1/farmer/market-rates"),
        ("GET", "/api/v1/farmer/market-rates/history"),
        ("GET", "/api/v1/farmer/transactions"),
        ("GET", "/api/v1/farmer/notifications"),
        ("GET", "/api/v1/farmer/notifications/unread-count"),
        ("PATCH", "/api/v1/farmer/notifications/{notification_id}/read"),
        ("POST", "/api/v1/farmer/notifications/read-all"),
        ("POST", "/api/v1/farmer/notifications/fcm-token"),
        ("GET", "/api/v1/public/stats"),
        ("GET", "/api/v1/public/market-rates"),
        ("GET", "/api/v1/public/market-rates/history"),
        ("GET", "/api/v1/public/seeds"),
        ("POST", "/api/v1/public/enquiries"),
    ]
    missing = [ep for ep in expected if ep not in routes]
    assert not missing, f"Farmer Web endpoints missing from backend OpenAPI: {missing}"
