from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Integer, String, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from database import Base


class OrderReminder(Base):
    """One row per (order, status, moment-the-status-began). The unique constraint is what guarantees an
    unchanged order is reminded about exactly once, even across restarts or multiple app instances."""
    __tablename__ = "order_reminders"

    id: Mapped[int] = mapped_column(primary_key=True)
    order_id: Mapped[int] = mapped_column(ForeignKey("orders.id", ondelete="CASCADE"), nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(30), nullable=False)
    since: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)  # last update the reminder refers to
    minutes_waiting: Mapped[int] = mapped_column(Integer, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    __table_args__ = (UniqueConstraint("order_id", "status", "since", name="uq_order_reminder_once"),)
