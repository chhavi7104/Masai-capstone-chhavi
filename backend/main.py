"""CampusBite API entrypoint.  Run:  uvicorn main:app --reload"""
import logging
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from slowapi.middleware import SlowAPIMiddleware
from sqlalchemy import text
from sqlalchemy.orm import Session

from config import settings
from database import check_connection, get_db, init_db
from middleware.request_logging import RequestLoggingMiddleware
from middleware.security import BodySizeLimitMiddleware, NullByteGuardMiddleware, SecurityHeadersMiddleware
from routers import (
    addresses, auth, cart, categories, deliveries, insights, menu, notifications, orders, payments, refunds, restaurants, reviews, users,
)
from services import scheduler, storage_service
from utils.exception_handlers import register_exception_handlers
from utils.logging_config import setup_logging
from utils.rate_limit import limiter

setup_logging()
logger = logging.getLogger("campusbite")


@asynccontextmanager
async def lifespan(app: FastAPI):
    errors, warnings = settings.production_problems()
    for w in warnings:
        logger.warning("Configuration: %s", w)
    if errors:
        for e in errors:
            logger.error("Configuration error: %s", e)
        raise RuntimeError("Invalid configuration: " + "; ".join(errors))
    logger.info("Starting %s v%s (environment=%s, storage=%s, gemini=%s, reminders=%s)", settings.APP_NAME, app.version, settings.ENVIRONMENT,
                settings.STORAGE_BACKEND, "configured" if settings.gemini_configured else "not configured", "on" if settings.REMINDERS_ENABLED else "off")
    check_connection()  # fail fast if the database is unreachable
    logger.info("Database connection OK")
    if settings.AUTO_CREATE_TABLES:
        init_db()
        logger.info("Database tables ensured")
    for sub in ("avatars", "food", "restaurants"):
        (settings.upload_path / sub).mkdir(parents=True, exist_ok=True)
    if settings.STORAGE_BACKEND == "supabase":
        storage_service.ensure_bucket()
    if settings.REMINDERS_ENABLED:
        scheduler.start_scheduler()
    try:
        yield
    finally:
        scheduler.stop_scheduler()
        logger.info("Shutdown complete")


app = FastAPI(
    title=settings.APP_NAME,
    version="3.0.0",
    description="CampusBite: auth, restaurants & menus, cart, orders, dummy payments, delivery, reviews, refunds, notifications, Gemini order insights, background reminders.",
    lifespan=lifespan,
    docs_url=None if settings.is_production else "/docs",
    redoc_url=None if settings.is_production else "/redoc",
    openapi_url=None if settings.is_production else "/openapi.json",
)

app.state.limiter = limiter
register_exception_handlers(app)

# Middleware: last added = outermost. CORS must be outermost so even 429/413 carry CORS headers.
app.add_middleware(SlowAPIMiddleware)
app.add_middleware(BodySizeLimitMiddleware)
app.add_middleware(NullByteGuardMiddleware)
app.add_middleware(RequestLoggingMiddleware)
app.add_middleware(SecurityHeadersMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins_list,
    allow_credentials=False,  # bearer tokens, no cookies
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
    max_age=600,
)

settings.upload_path.mkdir(parents=True, exist_ok=True)
app.mount("/uploads", StaticFiles(directory=settings.upload_path), name="uploads")

for r in (
    auth.router, users.router, restaurants.router, categories.router, menu.router,           # Part 1
    cart.router, addresses.router, orders.router, payments.router, deliveries.router,        # Part 2
    reviews.router, refunds.router, notifications.router,
    insights.router,                                                                         # Part 3
):
    app.include_router(r)


@app.get("/", tags=["Health"], include_in_schema=False)
def root():
    return {"name": settings.APP_NAME, "status": "running"}


@app.get("/health", tags=["Health"])
def health(db: Session = Depends(get_db)):
    """Liveness + database connectivity (used by Render's health check). Reports which optional services are configured, never their keys."""
    try:
        db.execute(text("SELECT 1"))
    except Exception as e:
        logger.error("Health check: database unreachable (%s)", type(e).__name__)
        return JSONResponse(status_code=503, content={"status": "degraded", "database": "unreachable"})
    return {
        "status": "ok", "database": "connected", "version": app.version, "environment": settings.ENVIRONMENT,
        "services": {"storage": settings.STORAGE_BACKEND, "gemini_configured": settings.gemini_configured,
                     "reminders_running": scheduler.is_running()},
    }
