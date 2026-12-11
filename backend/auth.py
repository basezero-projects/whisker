"""HMAC verification middleware for engine endpoints called from the gateway.

Endpoints under /api/internal/ require an X-Whisker-Signature header signed
with the shared WHISKER_INTERNAL_SECRET. All other endpoints are unaffected
(loopback desktop requests do not need signatures).
"""
import hashlib
import hmac
import os
import time

from fastapi import Request
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware


_MAX_SKEW = 300


def _expected_sig(secret: str, body: bytes, ts: int) -> str:
    mac = hmac.new(secret.encode(), f"{ts}.".encode() + body, hashlib.sha256)
    return f"sha256={mac.hexdigest()}"


class HmacMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        if not request.url.path.startswith("/api/internal/"):
            return await call_next(request)

        secret = os.environ.get("WHISKER_INTERNAL_SECRET")
        if not secret:
            return JSONResponse(
                {"error": "WHISKER_INTERNAL_SECRET not configured"}, status_code=500
            )

        sig = request.headers.get("X-Whisker-Signature", "")
        ts_str = request.headers.get("X-Whisker-Timestamp", "")
        try:
            ts = int(ts_str)
        except (TypeError, ValueError):
            return JSONResponse({"error": "missing timestamp"}, status_code=401)

        if abs(int(time.time()) - ts) > _MAX_SKEW:
            return JSONResponse({"error": "timestamp skew"}, status_code=401)

        body = await request.body()
        expected = _expected_sig(secret, body, ts)
        if not hmac.compare_digest(expected, sig):
            return JSONResponse({"error": "bad signature"}, status_code=401)

        return await call_next(request)
