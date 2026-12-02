"""Centralized exception handling. Every error uses one JSON shape:

    {"error": {"code": "...", "message": "...", "details": ..., "request_id": "..."}}

The request id also appears in the logs, so a user can quote it and a developer can find the trace.
Logs never include request bodies, SQL parameters or validation *values* (they may hold passwords).
"""
import logging

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from slowapi.errors import RateLimitExceeded
from sqlalchemy.exc import DataError, DBAPIError, IntegrityError, InterfaceError, OperationalError, SQLAlchemyError, TimeoutError as PoolTimeoutError
from starlette.exceptions import HTTPException as StarletteHTTPException

from utils.exceptions import AppException
from utils.logging_config import request_id_var

logger = logging.getLogger("campusbite.errors")

_STATUS_CODES = {
    400: "bad_request", 401: "unauthorized", 403: "forbidden", 404: "not_found",
    405: "method_not_allowed", 409: "conflict", 413: "payload_too_large",
    415: "unsupported_media_type", 422: "validation_error", 429: "rate_limited",
}


def _body(code: str, message: str, details=None) -> dict:
    return {"error": {"code": code, "message": message, "details": details, "request_id": request_id_var.get()}}


def _db_reason(exc: SQLAlchemyError) -> str:
    """Safe one-line description of a DB error: driver class + the server's first message line.
    Deliberately NOT str(exc), which embeds the SQL statement and its bound parameters."""
    orig = getattr(exc, "orig", None)
    first = (str(orig).splitlines() or [""])[0] if orig is not None else ""
    return f"{type(exc).__name__}/{type(orig).__name__ if orig is not None else '-'}: {first[:200]}"


def register_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(AppException)
    async def app_exception_handler(request: Request, exc: AppException):
        if exc.status_code >= 500:
            logger.error("%s %s -> %s (%s)", request.method, request.url.path, exc.code, exc.message)
        else:
            logger.info("%s %s -> %s: %s", request.method, request.url.path, exc.code, exc.message)
        return JSONResponse(status_code=exc.status_code, content=_body(exc.code, exc.message, exc.details), headers=exc.headers)

    @app.exception_handler(RequestValidationError)
    async def validation_handler(request: Request, exc: RequestValidationError):
        details = []
        for err in exc.errors():
            loc = [str(p) for p in err["loc"] if p not in ("body", "query", "path")]
            msg = err["msg"].removeprefix("Value error, ")
            details.append({"field": ".".join(loc) or "request", "message": msg})  # never echo err["input"]
        first = details[0] if details else {"field": "request", "message": "Invalid request"}
        message = f"{first['field']}: {first['message']}" if first["field"] != "request" else first["message"]
        logger.info("%s %s -> validation_error on %s", request.method, request.url.path, ", ".join(d["field"] for d in details) or "request")
        return JSONResponse(status_code=422, content=_body("validation_error", message, details))

    @app.exception_handler(StarletteHTTPException)
    async def http_exception_handler(request: Request, exc: StarletteHTTPException):
        code = _STATUS_CODES.get(exc.status_code, "http_error")
        return JSONResponse(status_code=exc.status_code, content=_body(code, str(exc.detail)), headers=getattr(exc, "headers", None))

    @app.exception_handler(RateLimitExceeded)
    async def rate_limit_handler(request: Request, exc: RateLimitExceeded):
        logger.warning("%s %s -> rate limited (%s)", request.method, request.url.path, exc.detail)
        return JSONResponse(status_code=429, content=_body("rate_limited", "Too many requests. Please slow down and try again shortly."),
                            headers={"Retry-After": "60"})

    @app.exception_handler(IntegrityError)
    async def integrity_handler(request: Request, exc: IntegrityError):
        logger.warning("Integrity error on %s %s: %s", request.method, request.url.path, _db_reason(exc))
        return JSONResponse(status_code=409, content=_body("conflict", "This change conflicts with existing data."))

    @app.exception_handler(DataError)
    async def data_error_handler(request: Request, exc: DataError):
        logger.warning("Data error on %s %s: %s", request.method, request.url.path, _db_reason(exc))
        return JSONResponse(status_code=400, content=_body("invalid_data", "Some of the submitted data isn't valid."))

    @app.exception_handler(OperationalError)
    @app.exception_handler(InterfaceError)
    @app.exception_handler(PoolTimeoutError)
    async def db_unavailable_handler(request: Request, exc: SQLAlchemyError):
        logger.error("Database unavailable on %s %s: %s", request.method, request.url.path, _db_reason(exc))
        return JSONResponse(status_code=503, content=_body("database_unavailable", "The database is temporarily unavailable. Please try again in a moment."),
                            headers={"Retry-After": "5"})

    @app.exception_handler(SQLAlchemyError)
    async def db_handler(request: Request, exc: SQLAlchemyError):
        if isinstance(exc, DBAPIError) and exc.connection_invalidated:
            return await db_unavailable_handler(request, exc)
        logger.error("Database error on %s %s: %s", request.method, request.url.path, _db_reason(exc))
        return JSONResponse(status_code=500, content=_body("database_error", "A database error occurred. It has been logged."))

    @app.exception_handler(Exception)
    async def unhandled_handler(request: Request, exc: Exception):
        logger.error("Unhandled %s on %s %s", type(exc).__name__, request.method, request.url.path, exc_info=exc)
        return JSONResponse(status_code=500, content=_body("internal_error", "Something went wrong on our side. Quote the request id if you contact support."))
