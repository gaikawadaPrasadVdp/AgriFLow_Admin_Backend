"""
Double-submit cookie CSRF protection for browser cookie-authenticated requests.

Requests using `Authorization: Bearer ...` (mobile/API clients) are exempt.
State-changing requests (`POST`, `PUT`, `PATCH`, `DELETE`) authenticated via the
`agriflow_access_token` or `agriflow_refresh_token` cookie must provide an
`X-CSRF-Token` header matching the `agriflow_csrf_token` cookie.
"""
import hmac

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse

from app.core.config import settings

_UNSAFE_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})


class CSRFMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        if not settings.CSRF_ENABLED or request.method not in _UNSAFE_METHODS:
            return await call_next(request)

        # Bearer-authenticated API/mobile clients do not rely on ambient cookies.
        auth_header = request.headers.get("authorization", "")
        if auth_header.lower().startswith("bearer "):
            return await call_next(request)

        has_auth_cookie = bool(
            request.cookies.get(settings.AUTH_COOKIE_ACCESS_NAME)
            or request.cookies.get(settings.AUTH_COOKIE_REFRESH_NAME)
        )
        if not has_auth_cookie:
            return await call_next(request)

        # Login/register/OTP endpoints may be called even if a stale cookie exists.
        path = request.url.path
        prefix = settings.API_V1_PREFIX
        exempt_paths = (
            f"{prefix}/auth/login",
            f"{prefix}/farmer/auth/login",
            f"{prefix}/auth/refresh",
            f"{prefix}/farmer/auth/refresh",
            f"{prefix}/auth/register",
            f"{prefix}/auth/send-otp",
            f"{prefix}/auth/verify-otp",
            f"{prefix}/auth/forgot-password/",
            f"{prefix}/public/",
        )
        if any(path.startswith(ep) for ep in exempt_paths):
            return await call_next(request)

        csrf_cookie = request.cookies.get(settings.AUTH_COOKIE_CSRF_NAME) or ""
        csrf_header = request.headers.get("x-csrf-token") or ""
        if not csrf_cookie or not csrf_header or not hmac.compare_digest(csrf_cookie, csrf_header):
            return JSONResponse(
                status_code=403,
                content={
                    "error": {
                        "code": "CSRF_INVALID",
                        "message": "CSRF token missing or invalid",
                        "details": None,
                    }
                },
            )

        return await call_next(request)
