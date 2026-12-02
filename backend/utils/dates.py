from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from config import settings

try:
    LOCAL_TZ = ZoneInfo(settings.APP_TIMEZONE)
except ZoneInfoNotFoundError:  # e.g. Windows without tzdata
    LOCAL_TZ = timezone.utc


def day_start(d: date) -> datetime:
    return datetime.combine(d, time.min, tzinfo=LOCAL_TZ).astimezone(timezone.utc)


def date_range_utc(date_from: date | None, date_to: date | None) -> tuple[datetime | None, datetime | None]:
    """Inclusive local-calendar-day range -> [start, end) in UTC for querying timestamptz columns."""
    start = day_start(date_from) if date_from else None
    end = day_start(date_to + timedelta(days=1)) if date_to else None
    return start, end


def today_start_utc() -> datetime:
    return day_start(datetime.now(LOCAL_TZ).date())


def now_utc() -> datetime:
    return datetime.now(timezone.utc)
