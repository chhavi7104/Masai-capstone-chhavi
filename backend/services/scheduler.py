"""Background jobs (APScheduler, in-process). Today: the stale-order reminder check.

Safe with several app instances because reminder de-duplication lives in the database, not in this process.
"""
import logging

from apscheduler.schedulers.background import BackgroundScheduler

from config import settings
from database import SessionLocal
from services import reminder_service

logger = logging.getLogger("campusbite.scheduler")
_scheduler: BackgroundScheduler | None = None


def run_reminder_job() -> int:
    """One scheduler tick. Never raises: a failing tick must not kill the schedule."""
    try:
        with SessionLocal() as db:
            ids = reminder_service.check_stale_orders(db)
        if ids:
            logger.info("Reminder job created %d reminder(s)", len(ids))
        return len(ids)
    except Exception:
        logger.error("Reminder job failed", exc_info=True)
        return 0


def start_scheduler(interval_seconds: int | None = None) -> BackgroundScheduler:
    global _scheduler
    if _scheduler is not None and _scheduler.running:
        return _scheduler
    _scheduler = BackgroundScheduler(timezone="UTC")
    _scheduler.add_job(run_reminder_job, "interval", seconds=interval_seconds or settings.REMINDER_CHECK_INTERVAL_SECONDS,
                       id="stale_order_reminders", max_instances=1, coalesce=True, misfire_grace_time=30, replace_existing=True)
    _scheduler.start()
    logger.info("Scheduler started: stale-order reminders every %ss (threshold %d min)",
                interval_seconds or settings.REMINDER_CHECK_INTERVAL_SECONDS, settings.REMINDER_AFTER_MINUTES)
    return _scheduler


def stop_scheduler() -> None:
    global _scheduler
    if _scheduler is not None and _scheduler.running:
        _scheduler.shutdown(wait=False)
        logger.info("Scheduler stopped")
    _scheduler = None


def is_running() -> bool:
    return _scheduler is not None and _scheduler.running
