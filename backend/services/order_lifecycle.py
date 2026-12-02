"""The order state machine. EVERY status change goes through `transition()`, so the
rules below are enforced identically no matter which endpoint triggered it.

    PENDING ──owner──► ACCEPTED ──owner──► PREPARING ──owner──► READY_FOR_PICKUP
       │ │                 │                                         │ partner
       │ └─owner─► REJECTED│                                         ▼
       └─customer─► CANCELLED ◄─customer─┘                   OUT_FOR_DELIVERY
                                                                     │ partner
    REFUNDED ◄─owner─ REFUND_REQUESTED ◄─customer─ DELIVERED ◄───────┘
                          └──owner (reject)──► DELIVERED
"""
from sqlalchemy.orm import Session

from config import settings
from models import Order, OrderStatus as S, OrderStatusEvent, PaymentStatus, User, UserRole
from services import notification_service as ns
from services import payment_service
from utils.dates import now_utc
from utils.exceptions import BadRequestError, ConflictError, ForbiddenError, InvalidTransitionError

CUSTOMER, OWNER, PARTNER = "CUSTOMER", "OWNER", "PARTNER"

# from_status -> {to_status: {roles allowed to perform it}}
TRANSITIONS: dict[S, dict[S, set[str]]] = {
    S.PENDING: {S.ACCEPTED: {OWNER}, S.REJECTED: {OWNER}, S.CANCELLED: {CUSTOMER}},
    S.ACCEPTED: {S.PREPARING: {OWNER}, S.CANCELLED: {CUSTOMER}},
    S.PREPARING: {S.READY_FOR_PICKUP: {OWNER}},
    S.READY_FOR_PICKUP: {S.OUT_FOR_DELIVERY: {PARTNER}},
    S.OUT_FOR_DELIVERY: {S.DELIVERED: {PARTNER}},
    S.DELIVERED: {S.REFUND_REQUESTED: {CUSTOMER}},
    S.REFUND_REQUESTED: {S.REFUNDED: {OWNER}, S.DELIVERED: {OWNER}},  # approve / reject the refund
    S.REJECTED: {}, S.CANCELLED: {}, S.REFUNDED: {},
}
TERMINAL = {S.REJECTED, S.CANCELLED, S.REFUNDED}
PRE_PICKUP = {S.ACCEPTED, S.PREPARING, S.READY_FOR_PICKUP}
IN_PROGRESS = {S.PENDING, S.ACCEPTED, S.PREPARING, S.READY_FOR_PICKUP, S.OUT_FOR_DELIVERY}
LABELS = {s: s.value.replace("_", " ").lower() for s in S}


def actor_kind(user: User) -> str:
    if user.role == UserRole.CUSTOMER:
        return CUSTOMER
    if user.role in (UserRole.RESTAURANT_OWNER, UserRole.ADMIN):  # admin acts with restaurant authority
        return OWNER
    return PARTNER


def _performers_of(to: S) -> set[str]:
    return {k for edges in TRANSITIONS.values() for t, kinds in edges.items() if t == to for k in kinds}


def add_event(db: Session, order: Order, from_status, to_status, actor: User | None, note: str | None = None) -> None:
    db.add(OrderStatusEvent(
        order_id=order.id, from_status=getattr(from_status, "value", from_status), to_status=getattr(to_status, "value", to_status),
        note=note, changed_by_id=actor.id if actor else None, actor_role=actor_kind(actor) if actor else "SYSTEM",
    ))


def transition(db: Session, order: Order, to: S, actor: User, reason: str | None = None, notify: bool = True) -> None:
    """Validate and apply a status change. Caller must hold a row lock on `order` and commit."""
    kind = actor_kind(actor)
    if kind not in _performers_of(to):
        raise ForbiddenError(f"You are not allowed to set an order to {LABELS[to]}")
    allowed = TRANSITIONS[order.status]
    if to not in allowed:
        raise InvalidTransitionError(
            f"An order that is {LABELS[order.status]} can't be changed to {LABELS[to]}",
            details={"current": order.status.value, "allowed": [t.value for t, k in allowed.items() if kind in k]},
        )
    if kind not in allowed[to]:
        raise ForbiddenError(f"You are not allowed to set an order to {LABELS[to]}")

    # ---- preconditions ----
    if to == S.ACCEPTED and order.payment_status != PaymentStatus.SUCCESS:
        raise ConflictError("This order hasn't been paid yet")
    if to == S.REJECTED and not (reason and reason.strip()):
        raise BadRequestError("A reason is required when rejecting an order")
    if to in (S.OUT_FOR_DELIVERY, S.DELIVERED) and actor.role == UserRole.DELIVERY_PARTNER:
        if order.delivery_partner_id != actor.id:
            raise ForbiddenError("This order is not assigned to you")
        if order.delivery_accepted_at is None:
            raise ConflictError("Accept the delivery before updating its status")

    prev = order.status
    order.status = to

    # ---- side effects ----
    refunded = False
    if to == S.REJECTED:
        order.rejection_reason = reason.strip()
        refunded = payment_service.refund_for_order(db, order)
    elif to == S.CANCELLED:
        order.cancellation_reason = (reason or "").strip() or None
        refunded = payment_service.refund_for_order(db, order)
    elif to == S.DELIVERED and prev == S.OUT_FOR_DELIVERY:
        order.delivered_at = now_utc()

    add_event(db, order, prev, to, actor, (reason or "").strip() or None)
    db.flush()
    if notify:
        _notify(db, order, prev, to, actor, refunded)


def _notify(db: Session, order: Order, prev: S, to: S, actor: User, refunded: bool) -> None:
    n, num, cust, owner, partner = ns.notify, order.order_number, order.customer_id, order.restaurant.owner_id, order.delivery_partner_id
    rest = order.restaurant.name
    if to == S.ACCEPTED:
        n(db, cust, "ORDER_ACCEPTED", "Order accepted", f"{rest} accepted order {num}.", order.id)
    elif to == S.REJECTED:
        extra = " Your payment has been refunded." if refunded else ""
        n(db, cust, "ORDER_REJECTED", "Order rejected", f"{rest} couldn't accept order {num}: {order.rejection_reason}.{extra}", order.id)
    elif to == S.PREPARING:
        n(db, cust, "ORDER_PREPARING", "Preparing your food", f"{rest} started preparing order {num}.", order.id)
    elif to == S.READY_FOR_PICKUP:
        n(db, cust, "ORDER_READY", "Order ready for pickup", f"Order {num} is ready and waiting for the delivery partner.", order.id)
        n(db, partner, "ORDER_READY", "Order ready for pickup", f"Order {num} is ready at {rest}. You can pick it up now.", order.id)
    elif to == S.OUT_FOR_DELIVERY:
        n(db, cust, "ORDER_OUT_FOR_DELIVERY", "Out for delivery", f"Order {num} is on its way to you.", order.id)
        n(db, owner, "ORDER_OUT_FOR_DELIVERY", "Order picked up", f"Order {num} was picked up for delivery.", order.id)
    elif to == S.DELIVERED and prev == S.OUT_FOR_DELIVERY:
        n(db, cust, "ORDER_DELIVERED", "Order delivered", f"Order {num} has been delivered. Enjoy! You can now rate it.", order.id)
        n(db, owner, "ORDER_DELIVERED", "Order delivered", f"Order {num} was delivered.", order.id)
    elif to == S.CANCELLED:
        extra = " Your payment has been refunded." if refunded else ""
        n(db, cust, "ORDER_CANCELLED", "Order cancelled", f"Order {num} was cancelled.{extra}", order.id)
        if order.paid_at:
            n(db, owner, "ORDER_CANCELLED", "Order cancelled by customer", f"Order {num} was cancelled by the customer.", order.id)
        n(db, partner, "ORDER_CANCELLED", "Delivery cancelled", f"Order {num} was cancelled. No pickup needed.", order.id)


def available_actions(order: Order, user: User) -> list[str]:
    """What this user may do with this order right now. The UI renders buttons from this list,
    so frontend and backend rules can't drift apart."""
    kind, s, acts = actor_kind(user), order.status, []
    paid = order.payment_status == PaymentStatus.SUCCESS
    if kind == CUSTOMER and order.customer_id == user.id:
        if s == S.PENDING and order.payment_status in (PaymentStatus.PENDING, PaymentStatus.FAILED):
            acts.append("pay")
        if s in (S.PENDING, S.ACCEPTED):
            acts.append("cancel")
        if s == S.DELIVERED:
            within = order.delivered_at is not None and (now_utc() - order.delivered_at).days < settings.REFUND_WINDOW_DAYS
            if paid and order.refund is None and within:
                acts.append("request_refund")
            if order.review is None:
                acts.append("review")
    elif kind == OWNER:
        if s == S.PENDING and paid:
            acts += ["accept", "reject"]
        if s == S.ACCEPTED:
            acts.append("prepare")
        if s == S.PREPARING:
            acts.append("ready")
        if s in PRE_PICKUP:
            acts.append("assign")
        if s == S.REFUND_REQUESTED:
            acts += ["approve_refund", "reject_refund"]
    elif kind == PARTNER and order.delivery_partner_id == user.id:
        if s in PRE_PICKUP and order.delivery_accepted_at is None:
            acts += ["accept_delivery", "decline_delivery"]
        if s == S.READY_FOR_PICKUP and order.delivery_accepted_at is not None:
            acts.append("pickup")
        if s == S.OUT_FOR_DELIVERY:
            acts.append("deliver")
    return acts
