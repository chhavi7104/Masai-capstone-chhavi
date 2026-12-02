from datetime import date

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from models import Order, OrderStatus as S, User, UserRole
from services import notification_service as ns, order_lifecycle as lc, order_service as os_
from utils.dates import date_range_utc, now_utc, today_start_utc
from utils.exceptions import ConflictError, NotFoundError
from utils.pagination import PageParams, like_pattern, paginate

ACTIVE = lc.PRE_PICKUP | {S.OUT_FOR_DELIVERY}
DONE = {S.DELIVERED, S.REFUND_REQUESTED, S.REFUNDED}


def serialize(order: Order, user: User) -> dict:
    return {
        "order_id": order.id, "order_number": order.order_number, "status": order.status, "payment_status": order.payment_status,
        "accepted": order.delivery_accepted_at is not None, "assigned_at": order.assigned_at,
        "created_at": order.created_at, "delivered_at": order.delivered_at,
        "restaurant_name": order.restaurant.name, "restaurant_address": order.restaurant.address, "restaurant_phone": order.restaurant.phone,
        "customer_name": order.delivery_name, "customer_phone": order.delivery_phone, "customer_address": order.delivery_address,
        "landmark": order.delivery_landmark, "notes": order.notes,
        "items": [{"name": i.item_name, "quantity": i.quantity} for i in order.items],
        "total_amount": order.total_amount, "actions": lc.available_actions(order, user),
    }


def _scope_filters(scope: str) -> list:
    if scope == "assigned":    # waiting for the partner to accept
        return [Order.delivery_accepted_at.is_(None), Order.status.in_(lc.PRE_PICKUP)]
    if scope == "active":      # accepted and not yet delivered
        return [Order.delivery_accepted_at.is_not(None), Order.status.in_(ACTIVE)]
    if scope == "completed":
        return [Order.status.in_(DONE)]
    return []                  # "all" = full history


def list_deliveries(db: Session, user: User, params: PageParams, *, scope: str, statuses: list[S] | None, date_from: date | None,
                    date_to: date | None, q_text: str | None) -> dict:
    f = [Order.delivery_partner_id == user.id, *_scope_filters(scope)]
    if statuses:
        f.append(Order.status.in_(statuses))
    if q_text:
        f.append(Order.order_number.ilike(like_pattern(q_text), escape="\\"))
    start, end = date_range_utc(date_from, date_to)
    if start:
        f.append(Order.created_at >= start)
    if end:
        f.append(Order.created_at < end)
    stmt = select(Order).options(*os_._LOAD).where(*f).order_by(Order.assigned_at.desc().nulls_last(), Order.id.desc())
    page = paginate(db, stmt, select(func.count(Order.id)).where(*f), params)
    page["items"] = [serialize(o, user) for o in page["items"]]
    return page


def get_delivery(db: Session, user: User, order_id: int) -> dict:
    order = os_.get_accessible(db, user, order_id)
    if order.delivery_partner_id != user.id:
        raise NotFoundError("Delivery not found")
    return serialize(order, user)


def _mine(db: Session, user: User, order_id: int) -> Order:
    order = os_.get_accessible(db, user, order_id, lock=True)
    if order.delivery_partner_id != user.id:
        raise NotFoundError("Delivery not found")
    return order


def accept(db: Session, user: User, order_id: int) -> dict:
    order = _mine(db, user, order_id)
    if order.delivery_accepted_at is not None:
        raise ConflictError("You have already accepted this delivery")
    if order.status not in lc.PRE_PICKUP:
        raise ConflictError("This delivery can no longer be accepted")
    order.delivery_accepted_at = now_utc()
    lc.add_event(db, order, order.status, order.status, user, f"{user.full_name} accepted the delivery")
    ns.notify(db, order.restaurant.owner_id, "DELIVERY_ACCEPTED", "Delivery partner accepted", f"{user.full_name} accepted the delivery for order {order.order_number}.", order.id)
    db.commit()
    return get_delivery(db, user, order_id)


def decline(db: Session, user: User, order_id: int, reason: str | None) -> None:
    order = _mine(db, user, order_id)
    if order.delivery_accepted_at is not None or order.status not in lc.PRE_PICKUP:
        raise ConflictError("This delivery can't be declined any more")
    order.delivery_partner_id = None
    order.assigned_at = None
    lc.add_event(db, order, order.status, order.status, user, f"{user.full_name} declined the delivery" + (f": {reason.strip()}" if reason and reason.strip() else ""))
    ns.notify(db, order.restaurant.owner_id, "DELIVERY_DECLINED", "Delivery partner declined",
              f"{user.full_name} declined order {order.order_number}. Please assign another partner.", order.id)
    db.commit()


def update_status(db: Session, user: User, order_id: int, to: str) -> dict:
    order = _mine(db, user, order_id)
    lc.transition(db, order, S(to), user)  # all rules (accepted first, correct sequence, ownership) live in the lifecycle
    db.commit()
    return get_delivery(db, user, order_id)


def stats(db: Session, user: User) -> dict:
    mine = Order.delivery_partner_id == user.id
    count = lambda *f: db.scalar(select(func.count(Order.id)).where(mine, *f)) or 0
    return {
        "awaiting_acceptance": count(*_scope_filters("assigned")),
        "active": count(*_scope_filters("active")),
        "out_for_delivery": count(Order.status == S.OUT_FOR_DELIVERY),
        "completed": count(*_scope_filters("completed")),
        "completed_today": count(*_scope_filters("completed"), Order.delivered_at >= today_start_utc()),
        "total_assigned": count(),
    }


def list_partners(db: Session) -> list[dict]:
    active = (select(Order.delivery_partner_id.label("pid"), func.count(Order.id).label("n"))
              .where(Order.delivery_partner_id.is_not(None), Order.status.in_(ACTIVE)).group_by(Order.delivery_partner_id).subquery())
    rows = db.execute(select(User, func.coalesce(active.c.n, 0)).outerjoin(active, active.c.pid == User.id)
                      .where(User.role == UserRole.DELIVERY_PARTNER, User.is_active.is_(True)).order_by(User.full_name)).all()
    return [{"id": u.id, "full_name": u.full_name, "phone": u.phone, "active_deliveries": n} for u, n in rows]
