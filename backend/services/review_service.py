from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from models import Order, OrderStatus as S, Restaurant, Review, User, UserRole
from schemas.review import ReviewCreate
from services import notification_service as ns, order_service as os_
from utils.exceptions import ConflictError, ForbiddenError, NotFoundError
from utils.pagination import PageParams, paginate

_LOAD = (joinedload(Review.order), joinedload(Review.customer), joinedload(Review.restaurant))


def _mask(name: str) -> str:
    parts = name.split()
    return parts[0] + (f" {parts[-1][0]}." if len(parts) > 1 else "")


def serialize(r: Review) -> dict:
    return {"id": r.id, "order_id": r.order_id, "order_number": r.order.order_number, "restaurant_id": r.restaurant_id,
            "restaurant_name": r.restaurant.name, "reviewer_name": _mask(r.customer.full_name),
            "rating": r.rating, "comment": r.comment, "created_at": r.created_at}


def create_review(db: Session, user: User, data: ReviewCreate) -> dict:
    order = os_.get_accessible(db, user, data.order_id, lock=True)
    if order.customer_id != user.id:
        raise NotFoundError("Order not found")
    if order.status != S.DELIVERED:
        raise ConflictError("You can review an order once it has been delivered")
    if order.review is not None:
        raise ConflictError("You have already reviewed this order")
    review = Review(order_id=order.id, customer_id=user.id, restaurant_id=order.restaurant_id, rating=data.rating, comment=(data.comment or "").strip() or None)
    db.add(review)
    ns.notify(db, order.restaurant.owner_id, "NEW_REVIEW", "New review", f"{user.full_name.split()[0]} rated order {order.order_number} {data.rating}/5.", order.id)
    try:
        db.commit()
    except IntegrityError:  # two simultaneous submissions: the unique(order_id) constraint wins
        db.rollback()
        raise ConflictError("You have already reviewed this order")
    return serialize(db.scalar(select(Review).options(*_LOAD).where(Review.id == review.id)))


def _page(db: Session, filters: list, params: PageParams) -> dict:
    page = paginate(db, select(Review).options(*_LOAD).where(*filters).order_by(Review.created_at.desc(), Review.id.desc()),
                    select(func.count(Review.id)).where(*filters), params)
    page["items"] = [serialize(r) for r in page["items"]]
    return page


def list_mine(db: Session, user: User, params: PageParams) -> dict:
    return _page(db, [Review.customer_id == user.id], params)


def list_public(db: Session, restaurant_id: int, rating: int | None, params: PageParams) -> dict:
    if db.get(Restaurant, restaurant_id) is None:
        raise NotFoundError("Restaurant not found")
    f = [Review.restaurant_id == restaurant_id] + ([Review.rating == rating] if rating else [])
    return _page(db, f, params)


def list_for_owner(db: Session, user: User, restaurant_id: int | None, rating: int | None, params: PageParams) -> dict:
    f = []
    if user.role != UserRole.ADMIN:
        f.append(Review.restaurant_id.in_(select(Restaurant.id).where(Restaurant.owner_id == user.id)))
    if restaurant_id:
        f.append(Review.restaurant_id == restaurant_id)
    if rating:
        f.append(Review.rating == rating)
    return _page(db, f, params)


def summary(db: Session, user: User | None, restaurant_id: int | None) -> dict:
    """Average + distribution for one restaurant (public) or across the owner's restaurants."""
    f = []
    if restaurant_id:
        if db.get(Restaurant, restaurant_id) is None:
            raise NotFoundError("Restaurant not found")
        f.append(Review.restaurant_id == restaurant_id)
    else:
        if user is None or user.role not in (UserRole.RESTAURANT_OWNER, UserRole.ADMIN):
            raise ForbiddenError("Specify a restaurant_id")
        if user.role == UserRole.RESTAURANT_OWNER:
            f.append(Review.restaurant_id.in_(select(Restaurant.id).where(Restaurant.owner_id == user.id)))
    dist = {str(i): 0 for i in range(1, 6)}
    for rating, n in db.execute(select(Review.rating, func.count(Review.id)).where(*f).group_by(Review.rating)):
        dist[str(rating)] = n
    count = sum(dist.values())
    avg = round(sum(int(k) * v for k, v in dist.items()) / count, 2) if count else None
    return {"restaurant_id": restaurant_id, "average": avg, "count": count, "distribution": dist}
