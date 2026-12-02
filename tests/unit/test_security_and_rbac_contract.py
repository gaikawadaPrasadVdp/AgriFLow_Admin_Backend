"""Unit tests for Phase 3 security, RBAC, CSRF, and storage invariants (no DB required)."""
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.core.config import Settings, settings
from app.core.dependencies import SUPER_ADMIN_ONLY_PERMISSIONS, role_has_permission
from app.core.exceptions import ValidationError
from app.core.security import _sensitive_fernet
from app.integrations import storage
from app.middleware.csrf import CSRFMiddleware
from app.models.enums import UserRole


def test_production_validation_requires_distinct_sensitive_encryption_key():
    s = Settings(
        ENVIRONMENT="production",
        DATABASE_URL="postgresql+asyncpg://user:pass@db.example.com:5432/agriflow",
        REDIS_URL="redis://redis.example.com:6379/0",
        CORS_ALLOWED_ORIGINS="https://admin.agriflow.example.com",
        JWT_SECRET_KEY="a" * 40,
        SENSITIVE_ENCRYPTION_KEY="",
        STORAGE_PROVIDER="s3",
        S3_BUCKET="b",
        S3_ACCESS_KEY_ID="k",
        S3_SECRET_ACCESS_KEY="sec",
    )
    problems = s.validate_for_production()
    assert any("SENSITIVE_ENCRYPTION_KEY" in p for p in problems)

    s_same = s.model_copy(update={"SENSITIVE_ENCRYPTION_KEY": "a" * 40})
    problems_same = s_same.validate_for_production()
    assert any("distinct from JWT_SECRET_KEY" in p for p in problems_same)

    s_ok = s.model_copy(update={"SENSITIVE_ENCRYPTION_KEY": "b" * 40})
    problems_ok = s_ok.validate_for_production()
    assert not any("SENSITIVE_ENCRYPTION_KEY" in p for p in problems_ok)


def test_sensitive_fernet_refuses_jwt_fallback_in_production(monkeypatch):
    monkeypatch.setattr(settings, "ENVIRONMENT", "production")
    monkeypatch.setattr(settings, "SENSITIVE_ENCRYPTION_KEY", "")
    with pytest.raises(RuntimeError, match="SENSITIVE_ENCRYPTION_KEY"):
        _sensitive_fernet()


def test_decision_5_rbac_restricts_final_approval_and_payout_to_super_admin():
    for perm in ("grain_sale.review", "grain_sale.pay", "transaction.pay"):
        assert perm in SUPER_ADMIN_ONLY_PERMISSIONS
        assert not role_has_permission(UserRole.MANAGER, perm)
        assert not role_has_permission(UserRole.FARMER, perm)
        assert role_has_permission(UserRole.SUPER_ADMIN, perm)

    assert role_has_permission(UserRole.MANAGER, "grain_sale.inspect")
    assert role_has_permission(UserRole.MANAGER, "procurement.manage")
    assert role_has_permission(UserRole.MANAGER, "booking.review")
    assert role_has_permission(UserRole.MANAGER, "transaction.create")


def test_private_bucket_never_returns_public_supabase_url(monkeypatch):
    monkeypatch.setattr(settings, "STORAGE_PROVIDER", "supabase")
    monkeypatch.setattr(settings, "SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setattr(settings, "SUPABASE_SERVICE_ROLE_KEY", "")
    with pytest.raises(ValidationError):
        storage.read_url("farmer-documents/abc/doc.pdf")


def test_csrf_middleware_enforces_double_submit_for_cookie_auth(monkeypatch):
    monkeypatch.setattr(settings, "CSRF_ENABLED", True)
    mini = FastAPI()
    mini.add_middleware(CSRFMiddleware)

    @mini.post("/api/v1/crops")
    def create_crop():
        return {"ok": True}

    client = TestClient(mini)

    # Cookie-authenticated POST without CSRF header -> 403
    client.cookies.set(settings.AUTH_COOKIE_ACCESS_NAME, "fake-access")
    client.cookies.set(settings.AUTH_COOKIE_CSRF_NAME, "csrf-123")
    r_fail = client.post("/api/v1/crops")
    assert r_fail.status_code == 403
    assert r_fail.json()["error"]["code"] == "CSRF_INVALID"

    # Matching X-CSRF-Token header -> 200
    r_ok = client.post("/api/v1/crops", headers={"X-CSRF-Token": "csrf-123"})
    assert r_ok.status_code == 200

    # Bearer-authenticated POST without CSRF header -> 200
    r_bearer = client.post("/api/v1/crops", headers={"Authorization": "Bearer fake-access"})
    assert r_bearer.status_code == 200
