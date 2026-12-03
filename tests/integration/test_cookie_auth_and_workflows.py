"""Integration tests for HttpOnly cookie auth, double-submit CSRF, and cookie refresh rotation."""
from httpx import ASGITransport, AsyncClient

import app.main as m


async def test_browser_cookie_auth_csrf_and_refresh_flow(fake_redis, active_farmer):
    transport = ASGITransport(app=m.app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        # 1. Farmer login sets HttpOnly access/refresh cookies + JS-readable CSRF cookie
        login_resp = await ac.post(
            "/api/v1/farmer/auth/login",
            json={"phone": active_farmer.phone, "password": "testpass123"},
        )
        assert login_resp.status_code == 200, login_resp.text
        assert "agriflow_access_token" in ac.cookies
        assert "agriflow_refresh_token" in ac.cookies
        csrf = ac.cookies.get("agriflow_csrf_token")
        assert csrf

        # 2. Authenticated GET works via HttpOnly cookie alone (no Authorization header)
        me_resp = await ac.get("/api/v1/users/me")
        assert me_resp.status_code == 200
        assert me_resp.json()["data"]["id"] == str(active_farmer.id)

        # 2.5 Language preference persistence via PATCH /farmer/profile and GET /users/me
        lang_resp = await ac.patch(
            "/api/v1/farmer/profile",
            headers={"X-CSRF-Token": csrf},
            json={"preferred_language": "te"},
        )
        assert lang_resp.status_code == 200, lang_resp.text
        assert lang_resp.json()["data"]["preferred_language"] == "te"
        me_lang = await ac.get("/api/v1/users/me")
        assert me_lang.status_code == 200
        assert me_lang.json()["data"]["preferred_language"] == "te"

        # 3. Cookie-authenticated state-changing POST without X-CSRF-Token -> 403 CSRF_INVALID
        csrf_fail = await ac.post(
            "/api/v1/farmer/crops",
            json={"name": "Plot A", "crop_type": "Cotton", "acres": 2.0, "sowing_date": "2026-11-01"},
        )
        assert csrf_fail.status_code == 403
        assert csrf_fail.json()["error"]["code"] == "CSRF_INVALID"

        # 4. With X-CSRF-Token header -> 201 Created
        csrf_ok = await ac.post(
            "/api/v1/farmer/crops",
            headers={"X-CSRF-Token": csrf},
            json={"name": "Plot A", "crop_type": "Cotton", "acres": 2.0, "sowing_date": "2026-11-01"},
        )
        assert csrf_ok.status_code == 201, csrf_ok.text

        # 5. Cookie-based refresh without X-CSRF-Token -> 403; with X-CSRF-Token -> 200 & rotates
        ref_fail = await ac.post("/api/v1/farmer/auth/refresh", json={})
        assert ref_fail.status_code == 403
        ref_ok = await ac.post(
            "/api/v1/farmer/auth/refresh",
            headers={"X-CSRF-Token": csrf},
            json={},
        )
        assert ref_ok.status_code == 200, ref_ok.text
        new_csrf = ac.cookies.get("agriflow_csrf_token")
        assert new_csrf and new_csrf != csrf

        # 6. Logout with new CSRF token clears cookies and revokes sessions
        out_resp = await ac.post(
            "/api/v1/farmer/auth/logout",
            headers={"X-CSRF-Token": new_csrf},
        )
        assert out_resp.status_code == 200
        me_after = await ac.get("/api/v1/users/me")
        assert me_after.status_code == 401
