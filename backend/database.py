"""SQLAlchemy engine/session setup for Supabase (PostgreSQL)."""
import logging
from collections.abc import Generator

from sqlalchemy import create_engine, text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from config import settings

logger = logging.getLogger("campusbite.db")

connect_args = {"connect_timeout": 10}
if "sslmode=" not in settings.DATABASE_URL:
    connect_args["sslmode"] = settings.DB_SSLMODE

engine = create_engine(
    settings.DATABASE_URL,
    pool_pre_ping=True,  # drop dead connections (Supabase poolers recycle idle ones)
    pool_size=settings.DB_POOL_SIZE,
    max_overflow=settings.DB_MAX_OVERFLOW,
    pool_recycle=1800,
    connect_args=connect_args,
)

SessionLocal = sessionmaker(
    bind=engine, autoflush=False, autocommit=False, expire_on_commit=False
)


class Base(DeclarativeBase):
    pass


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def check_connection() -> bool:
    """Run a trivial query to verify database connectivity."""
    with engine.connect() as conn:
        conn.execute(text("SELECT 1"))
    return True


def init_db() -> None:
    """Create tables that don't exist yet. (Swap for Alembic migrations later.)"""
    import models  # noqa: F401  - registers all models on Base.metadata

    Base.metadata.create_all(bind=engine)
    if settings.ENABLE_RLS:
        enable_row_level_security()


def enable_row_level_security() -> int:
    """Turn on RLS (idempotent) for every app table so Supabase's public Data API can't read or write them.
    No policies are created, which means "deny" for the API roles (anon/authenticated). Returns how many tables were secured."""
    secured = 0
    for table in Base.metadata.sorted_tables:
        try:
            with engine.begin() as conn:
                conn.execute(text(f'ALTER TABLE "{table.name}" ENABLE ROW LEVEL SECURITY'))
            secured += 1
        except Exception as e:  # e.g. the DB user doesn't own the table; the app still works, but tell the operator
            logger.warning("Could not enable RLS on %s (%s): enable it manually, see README", table.name, type(e).__name__)
    logger.info("Row Level Security enabled on %d tables", secured)
    return secured
