import secrets
from datetime import date
from decimal import Decimal

from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session, joinedload, selectinload

from models import (
    Address, CartItem, Order, OrderItem, OrderStatus as S, PaymentStatus, Restaurant, Review, User, UserRole,
)
from config import settings
from schemas.order import OrderCreate
from services import cart_service, notification_service as ns, order_lifecycle as lc
from utils.dates import date_range_utc, now_utc, today_start_utc
from utils.exceptions import (
    BadRequestError, ConflictError, ForbiddenError, ItemUnavailableError, NotFoundError, PriceChangedError,
)
from utils.money import compute_totals, q
from utils.pagination import PageParams, SortOrder, like_pattern, paginate

_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # no 0/O/1/I to keep numbers readable over the phone
_LOAD = (
    selectinload(Order.items), joinedload(Order.restaurant), joinedload(Order.customer),
    joinedload(Order.delivery_partner), joinedload(Order.refund), joinedload(Order.review),
)


def _new_number(db: Session) -> str:
    for _ in range(8):
        num = "CB-" + "".join(secrets.choice(_ALPHABET) for _ in range(8))
        if not db.scalar(select(Order.id).where(Order.order_number == num)):
            return num
    raise ConflictError("Couldn't generate an order number, please retry")


# ------------------------------------------------------------------ placing
def create_order(db: Session, user: User, data: OrderCreate) -> Order:
    cart = cart_service.get_cart(db, user, lock=True)  # row lock serializes double-clicks / parallel tabs
    lines = cart_service.load_lines(db, cart)
    if not lines:
        raise BadRequestError("Your cart is empty")
    restaurant = db.get(Restaurant, cart.restaurant_id)
    if restaurant is None:
        raise BadRequestError("The restaurant for this cart no longer exists")
    if not restaurant.is_open:
        raise ConflictError(f"{restaurant.name} is closed right now")
    address = db.get(Address, data.address_id)
    if address is None or address.user_id != user.id:
        raise BadRequestError("Select one of your saved delivery addresses")

    unavailable = [ci.menu_item.name for ci in lines if not ci.menu_item.is_available]
    if unavailable:
        raise ItemUnavailableError("Some items are no longer available: " + ", ".join(unavailable), details={"items": unavailable})

    # Prices come from the menu NOW, never from the client.
    subtotal = sum((q(ci.menu_item.price * ci.quantity) for ci in lines), Decimal(0))
    fee, tax, total = compute_totals(subtotal)
    if data.expected_total is not None and q(data.expected_total) != total:
        raise PriceChangedError("Prices changed since you last looked. Review your cart and try again.", details={"new_total": float(total)})

    order = Order(
        order_number=_new_number(db), customer_id=user.id, restaurant_id=restaurant.id, address_id=address.id,
        status=S.PENDING, payment_status=PaymentStatus.PENDING,
        subtotal=q(subtotal), delivery_fee=fee, tax_amount=tax, total_amount=total,
        delivery_name=address.recipient_name, delivery_phone=address.phone,
        delivery_address=address.address_line + (f", {address.pincode}" if address.pincode else ""),
        delivery_landmark=address.landmark, notes=data.notes or None,
    )
    for ci in lines:
        mi = ci.menu_item
        order.items.append(OrderItem(menu_item_id=mi.id, item_name=mi.name, unit_price=mi.price, quantity=ci.quantity, line_total=q(mi.price * ci.quantity)))
    db.add(order)
    db.flush()
    lc.add_event(db, order, None, S.PENDING, user, "Order placed")
    ns.notify(db, user.id, "ORDER_PLACED", "Order placed", f"Order {order.order_number} from {restaurant.name} was placed. Complete the payment to send it to the restaurant.", order.id)
    for ci in lines:
        db.delete(ci)
    cart.restaurant_id = None
    db.commit()
    return load(db, order.id)


# ------------------------------------------------------------------ access / loading
def load(db: Session, order_id: int, lock: bool = False) -> Order | None:
    if lock:
        # lock only the orders row first (FOR UPDATE can't combine with outer joins), then load relations
        db.execute(select(Order.id).where(Order.id == order_id).with_for_update())
    return db.scalar(select(Order).options(*_LOAD).where(Order.id == order_id).execution_options(populate_existing=True))


def can_access(order: Order, user: User) -> bool:
    if user.role == UserRole.ADMIN:
        return True
    if user.role == UserRole.CUSTOMER:
        return order.customer_id == user.id
    if user.role == UserRole.RESTAURANT_OWNER:
        return order.restaurant.owner_id == user.id and order.paid_at is not None  # unpaid orders aren't real yet
    return order.delivery_partner_id == user.id


def get_accessible(db: Session, user: User, order_id: int, lock: bool = False) -> Order:
    order = load(db, order_id, lock)
    if order is None or not can_access(order, user):
        raise NotFoundError("Order not found")  # same answer for "doesn't exist" and "not yours"
    return order


# ------------------------------------------------------------------ lifecycle entry points
OWNER_TARGETS = {S.ACCEPTED, S.REJECTED, S.PREPARING, S.READY_FOR_PICKUP}


def owner_update_status(db: Session, user: User, order_id: int, to: S, reason: str | None) -> Order:
    if to not in OWNER_TARGETS:
        # cancel / deliver / refund have their own dedicated flows and actors
        raise ForbiddenError("This status can't be set from here")
    order = get_accessible(db, user, order_id, lock=True)
    lc.transition(db, order, to, user, reason)
    db.commit()
    return load(db, order_id)


def cancel_order(db: Session, user: User, order_id: int, reason: str | None) -> Order:
    order = get_accessible(db, user, order_id, lock=True)
    lc.transition(db, order, S.CANCELLED, user, reason)
    db.commit()
    return load(db, order_id)


def assign_partner(db: Session, user: User, order_id: int, partner_id: int | None) -> Order:
    order = get_accessible(db, user, order_id, lock=True)
    if order.status not in lc.PRE_PICKUP:
        raise ConflictError("A delivery partner can only be assigned to accepted orders that haven't been picked up yet")
    if partner_id is None:
        partner = _least_busy_partner(db)
        if partner is None:
            raise ConflictError("No delivery partners are available right now")
    else:
        partner = db.get(User, partner_id)
        if partner is None or partner.role != UserRole.DELIVERY_PARTNER or not partner.is_active:
            raise BadRequestError("Choose an active delivery partner")
    previous = order.delivery_partner
    order.delivery_partner_id = partner.id
    order.assigned_at = now_utc()
    order.delivery_accepted_at = None
    lc.add_event(db, order, order.status, order.status, user, f"Delivery partner assigned: {partner.full_name}")
    ns.notify(db, order.customer_id, "DELIVERY_ASSIGNED", "Delivery partner assigned", f"{partner.full_name} will deliver order {order.order_number}.", order.id)
    ns.notify(db, partner.id, "DELIVERY_ASSIGNED", "New delivery assigned", f"Order {order.order_number} from {order.restaurant.name} was assigned to you. Please accept it.", order.id)
    if previous and previous.id != partner.id:
        ns.notify(db, previous.id, "DELIVERY_UNASSIGNED", "Delivery reassigned", f"Order {order.order_number} was reassigned to another partner.", order.id)
    db.commit()
    return load(db, order_id)


def _least_busy_partner(db: Session) -> User | None:
    active = (select(Order.delivery_partner_id, func.count(Order.id).label("n"))
              .where(Order.delivery_partner_id.is_not(None), Order.status.in_([S.ACCEPTED, S.PREPARING, S.READY_FOR_PICKUP, S.OUT_FOR_DELIVERY]))
              .group_by(Order.delivery_partner_id).subquery())
    stmt = (select(User).outerjoin(active, active.c.delivery_partner_id == User.id)
            .where(User.role == UserRole.DELIVERY_PARTNER, User.is_active.is_(True))
            .order_by(func.coalesce(active.c.n, 0), User.id).limit(1))
    return db.scalar(stmt)


# ------------------------------------------------------------------ queries
def scope_filter(user: User):
    if user.role == UserRole.CUSTOMER:
        return Order.customer_id == user.id
    if user.role == UserRole.RESTAURANT_OWNER:
        return and_(Order.restaurant_id.in_(select(Restaurant.id).where(Restaurant.owner_id == user.id)), Order.paid_at.is_not(None))
    if user.role == UserRole.ADMIN:
        return Order.id.is_not(None)
    raise ForbiddenError("Delivery partners use /deliveries to see their orders")


SORT = {"created_at": Order.created_at, "total_amount": Order.total_amount}


def list_orders(db: Session, user: User, params: PageParams, *, statuses: list[S] | None, payment_status: PaymentStatus | None,
                restaurant_id: int | None, q_text: str | None, date_from: date | None, date_to: date | None,
                sort_by: str, order: SortOrder) -> dict:
    filters = [scope_filter(user)]
    if statuses:
        filters.append(Order.status.in_(statuses))
    if payment_status:
        filters.append(Order.payment_status == payment_status)
    if restaurant_id:
        filters.append(Order.restaurant_id == restaurant_id)
    if q_text:
        pat = like_pattern(q_text)
        cond = Order.order_number.ilike(pat, escape="\\")
        if user.role != UserRole.CUSTOMER:
            cond = or_(cond, Order.customer_id.in_(select(User.id).where(User.full_name.ilike(pat, escape="\\"))))
        else:
            cond = or_(cond, Order.restaurant_id.in_(select(Restaurant.id).where(Restaurant.name.ilike(pat, escape="\\"))))
        filters.append(cond)
    start, end = date_range_utc(date_from, date_to)
    if start:
        filters.append(Order.created_at >= start)
    if end:
        filters.append(Order.created_at < end)
    col = SORT[sort_by]
    stmt = select(Order).options(*_LOAD).where(*filters).order_by(col.desc() if order == "desc" else col.asc(), Order.id.desc())
    page = paginate(db, stmt, select(func.count(Order.id)).where(*filters), params)
    page["items"] = [summary(o, user) for o in page["items"]]
    return page


def stats(db: Session, user: User, restaurant_id: int | None, date_from: date | None, date_to: date | None) -> dict:
    base = [scope_filter(user)]
    if restaurant_id:
        base.append(Order.restaurant_id == restaurant_id)
    ranged = list(base)
    start, end = date_range_utc(date_from, date_to)
    if start:
        ranged.append(Order.created_at >= start)
    if end:
        ranged.append(Order.created_at < end)

    by_status = {s.value: 0 for s in S}
    for status, n in db.execute(select(Order.status, func.count(Order.id)).where(*ranged).group_by(Order.status)):
        by_status[status.value] = n
    live = [S.PENDING, S.ACCEPTED, S.PREPARING, S.READY_FOR_PICKUP, S.OUT_FOR_DELIVERY]
    money_filter = [*ranged, Order.payment_status == PaymentStatus.SUCCESS, Order.status.not_in([S.REJECTED, S.CANCELLED, S.REFUNDED])]
    total_money, money_orders = db.execute(select(func.coalesce(func.sum(Order.total_amount), 0), func.count(Order.id)).where(*money_filter)).one()
    out = {
        "total_orders": sum(by_status.values()), "by_status": by_status,
        "active_orders": sum(by_status[s.value] for s in live),
        "pending_orders": db.scalar(select(func.count(Order.id)).where(*base, Order.status == S.PENDING)) or 0,
        "today_orders": db.scalar(select(func.count(Order.id)).where(*base, Order.created_at >= today_start_utc())) or 0,
    }
    if user.role == UserRole.CUSTOMER:
        out["total_spent"] = q(total_money)
    else:
        from services import refund_service
        out["gross_sales"] = q(total_money)
        out["average_order_value"] = q(Decimal(total_money) / money_orders) if money_orders else q(0)
        rest_ids = select(Restaurant.id).where(Restaurant.owner_id == user.id) if user.role == UserRole.RESTAURANT_OWNER else select(Restaurant.id)
        rfilter = [Review.restaurant_id.in_(rest_ids)] + ([Review.restaurant_id == restaurant_id] if restaurant_id else [])
        avg, cnt = db.execute(select(func.avg(Review.rating), func.count(Review.id)).where(*rfilter)).one()
        out["average_rating"] = round(float(avg), 2) if avg is not None else None
        out["rating_count"] = cnt
        out["pending_refunds"] = refund_service.pending_count(db, user, restaurant_id)
    return out


# ------------------------------------------------------------------ serialization
def _items_text(order: Order) -> str:
    parts = [f"{i.quantity}× {i.item_name}" for i in order.items[:3]]
    more = len(order.items) - 3
    return ", ".join(parts) + (f" +{more} more" if more > 0 else "")


def summary(order: Order, user: User) -> dict:
    return {
        "id": order.id, "order_number": order.order_number, "status": order.status, "payment_status": order.payment_status,
        "total_amount": order.total_amount, "item_count": sum(i.quantity for i in order.items), "items_text": _items_text(order),
        "restaurant_id": order.restaurant_id, "restaurant_name": order.restaurant.name, "restaurant_image_url": order.restaurant.image_url,
        "customer_name": order.customer.full_name, "created_at": order.created_at, "delivered_at": order.delivered_at,
        "delivery_partner_name": order.delivery_partner.full_name if order.delivery_partner else None,
        "actions": lc.available_actions(order, user),
    }


def detail(order: Order, user: User) -> dict:
    partner = order.delivery_partner
    accepted = order.delivery_accepted_at is not None
    d = summary(order, user)
    d.update({
        "items": order.items, "subtotal": order.subtotal, "delivery_fee": order.delivery_fee, "tax_amount": order.tax_amount,
        "delivery_name": order.delivery_name, "delivery_phone": order.delivery_phone, "delivery_address": order.delivery_address,
        "delivery_landmark": order.delivery_landmark, "notes": order.notes,
        "rejection_reason": order.rejection_reason, "cancellation_reason": order.cancellation_reason, "payment_method": order.payment_method,
        "restaurant_address": order.restaurant.address, "restaurant_phone": order.restaurant.phone,
        # a partner's phone is only shared once they've accepted the delivery
        "delivery_partner": {"id": partner.id, "full_name": partner.full_name, "phone": partner.phone if accepted else None} if partner else None,
        "delivery_accepted": accepted,
        "history": order.history, "payments": order.payments,
        "refund": order.refund, "review": order.review,
        "refund_window_days": settings.REFUND_WINDOW_DAYS,
    })
    return d
