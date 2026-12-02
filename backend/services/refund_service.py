from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload

from config import settings
from models import Order, OrderStatus as S, PaymentStatus, Refund, RefundStatus, Restaurant, User, UserRole
from schemas.refund import RefundCreate
from services import notification_service as ns, order_lifecycle as lc, order_service as os_, payment_service
from utils.dates import now_utc
from utils.exceptions import BadRequestError, ConflictError, ForbiddenError, NotFoundError
from utils.pagination import PageParams, paginate

_LOAD = (joinedload(Refund.order).joinedload(Order.restaurant), joinedload(Refund.order).joinedload(Order.customer))


def serialize(r: Refund) -> dict:
    return {
        "id": r.id, "order_id": r.order_id, "order_number": r.order.order_number, "restaurant_id": r.restaurant_id,
        "restaurant_name": r.order.restaurant.name, "customer_name": r.order.customer.full_name, "amount": r.amount,
        "reason": r.reason, "status": r.status, "rejection_reason": r.rejection_reason,
        "created_at": r.created_at, "decided_at": r.decided_at,
    }


def _scope(user: User):
    if user.role == UserRole.CUSTOMER:
        return Refund.customer_id == user.id
    if user.role == UserRole.RESTAURANT_OWNER:
        return Refund.restaurant_id.in_(select(Restaurant.id).where(Restaurant.owner_id == user.id))
    if user.role == UserRole.ADMIN:
        return Refund.id.is_not(None)
    raise ForbiddenError("Refunds aren't available for this account type")


def pending_count(db: Session, user: User, restaurant_id: int | None = None) -> int:
    f = [_scope(user), Refund.status == RefundStatus.REQUESTED]
    if restaurant_id:
        f.append(Refund.restaurant_id == restaurant_id)
    return db.scalar(select(func.count(Refund.id)).where(*f)) or 0


def list_refunds(db: Session, user: User, params: PageParams, status: RefundStatus | None, restaurant_id: int | None) -> dict:
    f = [_scope(user)]
    if status:
        f.append(Refund.status == status)
    if restaurant_id:
        f.append(Refund.restaurant_id == restaurant_id)
    page = paginate(db, select(Refund).options(*_LOAD).where(*f).order_by(Refund.created_at.desc(), Refund.id.desc()),
                    select(func.count(Refund.id)).where(*f), params)
    page["items"] = [serialize(r) for r in page["items"]]
    return page


def _get_visible(db: Session, user: User, refund_id: int) -> Refund:
    r = db.scalar(select(Refund).options(*_LOAD).where(Refund.id == refund_id, _scope(user)))
    if r is None:
        raise NotFoundError("Refund request not found")
    return r


def get_refund(db: Session, user: User, refund_id: int) -> dict:
    return serialize(_get_visible(db, user, refund_id))


def request_refund(db: Session, user: User, data: RefundCreate) -> dict:
    order = os_.get_accessible(db, user, data.order_id, lock=True)
    if order.customer_id != user.id:
        raise NotFoundError("Order not found")
    if order.status != S.DELIVERED:
        raise ConflictError("Refunds can only be requested for delivered orders")
    if order.payment_status != PaymentStatus.SUCCESS:
        raise ConflictError("This order has no payment to refund")
    if order.refund is not None:
        raise ConflictError("A refund has already been requested for this order")
    if order.delivered_at is None or (now_utc() - order.delivered_at).days >= settings.REFUND_WINDOW_DAYS:
        raise ConflictError(f"Refunds can only be requested within {settings.REFUND_WINDOW_DAYS} days of delivery")

    refund = Refund(order_id=order.id, customer_id=user.id, restaurant_id=order.restaurant_id, amount=order.total_amount, reason=data.reason.strip())
    db.add(refund)
    lc.transition(db, order, S.REFUND_REQUESTED, user, data.reason.strip(), notify=False)
    ns.notify(db, order.restaurant.owner_id, "REFUND_REQUESTED", "Refund requested",
              f"{order.customer.full_name} requested a refund for order {order.order_number}: {data.reason.strip()}", order.id)
    db.commit()
    return get_refund(db, user, refund.id)


def _decide_prelude(db: Session, user: User, refund_id: int):
    refund = _get_visible(db, user, refund_id)
    order = os_.get_accessible(db, user, refund.order_id, lock=True)
    db.refresh(refund)
    if refund.status != RefundStatus.REQUESTED:
        raise ConflictError(f"This refund request was already {refund.status.value.lower()}")
    if order.status != S.REFUND_REQUESTED:
        raise ConflictError("The order is not awaiting a refund decision")
    return refund, order


def approve(db: Session, user: User, refund_id: int) -> dict:
    refund, order = _decide_prelude(db, user, refund_id)
    lc.transition(db, order, S.REFUNDED, user, "Refund approved", notify=False)
    payment_service.refund_for_order(db, order)  # payment_status -> REFUNDED
    refund.status, refund.decided_by_id, refund.decided_at = RefundStatus.APPROVED, user.id, now_utc()
    ns.notify(db, order.customer_id, "REFUND_APPROVED", "Refund approved",
              f"Your refund of ₹{refund.amount} for order {order.order_number} was approved and the payment has been refunded.", order.id)
    db.commit()
    return get_refund(db, user, refund_id)


def reject(db: Session, user: User, refund_id: int, reason: str) -> dict:
    if not reason or not reason.strip():
        raise BadRequestError("A rejection reason is required")
    refund, order = _decide_prelude(db, user, refund_id)
    lc.transition(db, order, S.DELIVERED, user, f"Refund rejected: {reason.strip()}", notify=False)  # back to DELIVERED
    refund.status, refund.rejection_reason = RefundStatus.REJECTED, reason.strip()
    refund.decided_by_id, refund.decided_at = user.id, now_utc()
    ns.notify(db, order.customer_id, "REFUND_REJECTED", "Refund rejected",
              f"Your refund request for order {order.order_number} was rejected: {reason.strip()}", order.id)
    db.commit()
    return get_refund(db, user, refund_id)
