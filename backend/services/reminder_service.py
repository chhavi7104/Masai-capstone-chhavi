"""Reminders for restaurant owners about paid orders nobody has acted on.

Rule: a PENDING order whose last update (the moment it was paid, or its latest status change) is older than
REMINDER_AFTER_MINUTES gets ONE reminder to the restaurant's owner. As long as the order is unchanged no further
reminder is made; if its state changes and then stalls again, it qualifies again.
Add entries to REMINDER_RULES to remind about other statuses (the text is the "required action").
"""
import logging
from datetime import datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session, joinedload

from config import settings
from models import Order, OrderReminder, OrderStatus, OrderStatusEvent
from services import notification_service as ns
from utils.dates import now_utc

logger = logging.getLogger("campusbite.reminders")

REMINDER_RULES: dict[OrderStatus, str] = {
    OrderStatus.PENDING: "Accept or reject the order",
}


def humanize_minutes(minutes: int) -> str:
    if minutes < 60:
        return f"{minutes} minute{'s' if minutes != 1 else ''}"
    h, m = divmod(minutes, 60)
    return f"{h} hour{'s' if h != 1 else ''}" + (f" {m} minute{'s' if m != 1 else ''}" if m else "")


def _last_update(db: Session, order: Order) -> datetime:
    """When the order last changed in a way the restaurant could have reacted to."""
    last_event = db.scalar(select(func.max(OrderStatusEvent.created_at)).where(
        OrderStatusEvent.order_id == order.id, OrderStatusEvent.from_status != OrderStatusEvent.to_status))
    candidates = [t for t in (order.paid_at, last_event) if t is not None]
    return max(candidates)


def check_stale_orders(db: Session, now: datetime | None = None) -> list[int]:
    """Create reminders for every stale order that hasn't been reminded yet. Returns the reminded order ids."""
    now = now or now_utc()
    reminded: list[int] = []
    for status, action in REMINDER_RULES.items():
        cutoff = now - timedelta(minutes=settings.REMINDER_AFTER_MINUTES)
        candidates = db.scalars(
            select(Order).options(joinedload(Order.restaurant))
            .where(Order.status == status, Order.paid_at.is_not(None), Order.paid_at <= cutoff)
            .order_by(Order.paid_at)
        ).unique().all()
        for order in candidates:
            since = _last_update(db, order)
            if since > cutoff:
                continue  # something happened recently (e.g. a status change and back): not stale
            waited = int((now - since).total_seconds() // 60)
            # INSERT ... ON CONFLICT DO NOTHING: only the call that actually inserts the row sends the reminder.
            inserted = db.execute(
                pg_insert(OrderReminder).values(order_id=order.id, status=status.value, since=since, minutes_waiting=waited)
                .on_conflict_do_nothing(constraint="uq_order_reminder_once").returning(OrderReminder.id)
            ).scalar_one_or_none()
            if inserted is None:
                continue
            ns.notify(
                db, order.restaurant.owner_id, "ORDER_REMINDER", f"Order {order.order_number} needs your attention",
                f"Order {order.order_number} (ID {order.id}) at {order.restaurant.name} has had no update for {humanize_minutes(waited)}. "
                f"Action required: {action.lower()}.", order.id)
            db.commit()
            reminded.append(order.id)
            logger.info("Reminder sent: order %s (id %s) at '%s' pending for %d min", order.order_number, order.id, order.restaurant.name, waited)
    return reminded
