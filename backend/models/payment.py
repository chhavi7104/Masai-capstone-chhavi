from decimal import Decimal

from sqlalchemy import Enum, ForeignKey, Numeric, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from database import Base
from models.enums import PaymentMethod, PaymentStatus
from models.mixins import TimestampMixin


class Payment(TimestampMixin, Base):
    """One row per payment attempt (a failed attempt can be retried). Dummy gateway only:
    no card numbers or other sensitive payment data are ever collected or stored."""
    __tablename__ = "payments"

    id: Mapped[int] = mapped_column(primary_key=True)
    order_id: Mapped[int] = mapped_column(ForeignKey("orders.id", ondelete="CASCADE"), nullable=False, index=True)
    amount: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    method: Mapped[PaymentMethod] = mapped_column(Enum(PaymentMethod, name="payment_method"), nullable=False)
    status: Mapped[PaymentStatus] = mapped_column(Enum(PaymentStatus, name="payment_status", create_type=False), nullable=False)
    transaction_ref: Mapped[str] = mapped_column(String(40), unique=True, nullable=False)
    failure_reason: Mapped[str | None] = mapped_column(String(200))

    order: Mapped["Order"] = relationship(back_populates="payments")  # noqa: F821
