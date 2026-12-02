"""DUMMY payment gateway. It records an attempt and its simulated outcome; it never
sees card data. Replace `pay()` with a real provider integration (and set
DUMMY_PAYMENTS_ENABLED=false) before going live."""
import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from config import settings
from models import Order, OrderStatus, Payment, PaymentStatus, User
from schemas.payment import PayRequest
from services import notification_service as ns
from utils.dates import now_utc
from utils.exceptions import AppException, ConflictError, NotFoundError


class PaymentsDisabledError(AppException):
    status_code, code = 503, "payments_disabled"


def refund_for_order(db: Session, order: Order) -> bool:
    """Mark a successful payment as refunded (instant in the dummy gateway). Returns True if a refund happened."""
    if order.payment_status != PaymentStatus.SUCCESS:
        return False
    for p in reversed(order.payments):
        if p.status == PaymentStatus.SUCCESS:
            p.status = PaymentStatus.REFUNDED
            break
    order.payment_status = PaymentStatus.REFUNDED
    return True


def pay(db: Session, user: User, order_id: int, data: PayRequest) -> dict:
    if not settings.DUMMY_PAYMENTS_ENABLED:
        raise PaymentsDisabledError("Payments are not enabled on this server")
    order = db.scalar(select(Order).where(Order.id == order_id).with_for_update())
    if order is None or order.customer_id != user.id:
        raise NotFoundError("Order not found")
    if order.status != OrderStatus.PENDING or order.payment_status not in (PaymentStatus.PENDING, PaymentStatus.FAILED):
        raise ConflictError("This order can't be paid (it is already paid, cancelled or in progress)")

    ok = data.outcome == "SUCCESS"
    payment = Payment(
        order_id=order.id, amount=order.total_amount, method=data.method,
        status=PaymentStatus.SUCCESS if ok else PaymentStatus.FAILED,
        transaction_ref="DUMMY-" + uuid.uuid4().hex[:14].upper(),
        failure_reason=None if ok else "Payment declined by the simulated bank",
    )
    db.add(payment)
    order.payment_method = data.method.value
    order.payment_status = payment.status
    if ok:
        order.paid_at = now_utc()
        ns.notify(db, order.customer_id, "PAYMENT_SUCCESS", "Payment successful",
                  f"We received your payment for order {order.order_number}. Waiting for the restaurant to accept it.", order.id)
        ns.notify(db, order.restaurant.owner_id, "NEW_ORDER", "New order received",
                  f"Order {order.order_number} from {order.customer.full_name} is waiting for you to accept it.", order.id)
        message = "Payment successful. Your order has been sent to the restaurant."
    else:
        ns.notify(db, order.customer_id, "PAYMENT_FAILED", "Payment failed",
                  f"Your payment for order {order.order_number} didn't go through. You can try again.", order.id)
        message = "Payment failed. You can try again or cancel the order."
    db.commit()
    db.refresh(payment)
    return {"payment": payment, "order_id": order.id, "order_number": order.order_number,
            "order_status": order.status, "payment_status": order.payment_status, "message": message}


def list_for_order(db: Session, user: User, order_id: int) -> list[Payment]:
    order = db.get(Order, order_id)
    if order is None or order.customer_id != user.id:
        raise NotFoundError("Order not found")
    return list(order.payments)
