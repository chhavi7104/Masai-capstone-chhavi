"""One log line per request + a request id that ties the line, any error log and the response together."""
import logging
import re
import time
import uuid

from starlette.middleware.base import BaseHTTPMiddleware

from utils.logging_config import request_id_var

logger = logging.getLogger("campusbite.access")
_SAFE_ID = re.compile(r"^[A-Za-z0-9._-]{8,64}$")


class RequestLoggingMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request, call_next):
        incoming = request.headers.get("x-request-id", "")
        rid = incoming if _SAFE_ID.match(incoming) else uuid.uuid4().hex[:16]
        request_id_var.set(rid)  # not reset on purpose: error handlers that run after us still log/report this id
        start = time.perf_counter()
        client = request.client.host if request.client else "-"
        try:
            response = await call_next(request)
        except Exception:
            logger.error("%s %s -> unhandled exception after %.0f ms (client %s)", request.method, request.url.path,
                         (time.perf_counter() - start) * 1000, client, exc_info=True)
            raise
        ms = (time.perf_counter() - start) * 1000
        status = response.status_code
        user = getattr(request.state, "user_id", None)
        # Only the PATH is logged: query strings can carry search terms or tokens, and bodies/headers never are.
        msg = "%s %s -> %d in %.0f ms (client %s%s)" % (request.method, request.url.path, status, ms, client, f", user {user}" if user else "")
        if request.url.path == "/health":
            logger.debug(msg)
        elif status >= 500:
            logger.error(msg)
        elif status >= 400:
            logger.warning(msg)
        else:
            logger.info(msg)
        response.headers["X-Request-ID"] = rid
        return response
