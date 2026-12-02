"""Security headers and request body size limiting."""
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import JSONResponse

from utils.logging_config import request_id_var

from config import settings


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request, call_next):
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        response.headers.setdefault("Cross-Origin-Resource-Policy", "cross-origin")  # images used by the frontend origin
        if settings.is_production:
            response.headers.setdefault("Strict-Transport-Security", "max-age=63072000; includeSubDomains")
        return response


class BodySizeLimitMiddleware(BaseHTTPMiddleware):
    """Reject requests whose declared Content-Length exceeds the upload limit."""

    async def dispatch(self, request, call_next):
        length = request.headers.get("content-length")
        limit = settings.max_upload_bytes + 1024 * 1024  # multipart overhead headroom
        if length and length.isdigit() and int(length) > limit:
            return JSONResponse(
                status_code=413,
                content={"error": {"code": "payload_too_large",
                                   "message": f"Request body exceeds {settings.MAX_UPLOAD_MB} MB.",
                                   "details": None}},
            )
        return await call_next(request)


class NullByteGuardMiddleware:
    """PostgreSQL text cannot contain NUL (0x00); the driver raises and the request would end in a 500.
    Reject NUL bytes (raw or JSON-escaped as \\u0000) in the URL, query string and JSON bodies with a clean 400."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        target = (scope.get("raw_path") or b"") + b"?" + scope.get("query_string", b"")
        bad = b"\x00" in target or b"%00" in target.lower()
        ctype = next((v for k, v in scope["headers"] if k == b"content-type"), b"")
        if not bad and ctype.startswith(b"application/json"):
            messages, body = [], b""
            while True:
                msg = await receive()
                messages.append(msg)
                body += msg.get("body", b"")
                if msg["type"] != "http.request" or not msg.get("more_body", False):
                    break
            bad = b"\x00" in body or b"\\u0000" in body.lower()
            if not bad:
                pending = iter(messages)

                async def replay():
                    return next(pending, None) or await receive()

                receive = replay
        if bad:
            resp = JSONResponse(status_code=400, content={"error": {"code": "bad_request", "message": "The request contains an invalid null character.",
                                                                 "details": None, "request_id": request_id_var.get()}})
            return await resp(scope, receive, send)
        await self.app(scope, receive, send)
