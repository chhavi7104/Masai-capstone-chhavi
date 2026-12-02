from decimal import ROUND_HALF_UP, Decimal

from fastapi import UploadFile
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from models import MenuItem, Order, Restaurant, Review, User, UserRole
from schemas.restaurant import RestaurantCreate, RestaurantUpdate
from services import storage_service
from utils.exceptions import ConflictError, ForbiddenError, NotFoundError
from utils.pagination import PageParams, SortOrder, like_pattern, paginate

SORT_FIELDS = {
    "name": Restaurant.name,
    "created_at": Restaurant.created_at,
    "cuisine_type": Restaurant.cuisine_type,
}


def attach_counts(db: Session, restaurants: list[Restaurant]) -> list[Restaurant]:
    """Annotate each restaurant with item_count using a single grouped query."""
    counts: dict[int, int] = {}
    ids = [r.id for r in restaurants]
    if ids:
        rows = db.execute(
            select(MenuItem.restaurant_id, func.count(MenuItem.id))
            .where(MenuItem.restaurant_id.in_(ids))
            .group_by(MenuItem.restaurant_id)
        ).all()
        counts = {rid: n for rid, n in rows}
    ratings: dict[int, tuple[float, int]] = {}
    if ids:
        rows = db.execute(
            select(Review.restaurant_id, func.avg(Review.rating), func.count(Review.id))
            .where(Review.restaurant_id.in_(ids)).group_by(Review.restaurant_id)
        ).all()
        ratings = {rid: (float(Decimal(avg).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)), n) for rid, avg, n in rows}  # 4.25 -> 4.3
    for r in restaurants:
        r.item_count = counts.get(r.id, 0)
        r.rating_avg, r.rating_count = ratings.get(r.id, (None, 0))
    return restaurants


def get_or_404(db: Session, restaurant_id: int) -> Restaurant:
    restaurant = db.get(Restaurant, restaurant_id)
    if restaurant is None:
        raise NotFoundError("Restaurant not found")
    return restaurant


def assert_can_manage(restaurant: Restaurant, user: User) -> None:
    """Only the owning restaurant owner (or an admin) may modify a restaurant or its menu."""
    if user.role == UserRole.ADMIN:
        return
    if user.role != UserRole.RESTAURANT_OWNER or restaurant.owner_id != user.id:
        raise ForbiddenError("You can only manage your own restaurants")


def get_detail(db: Session, restaurant_id: int) -> Restaurant:
    r = get_or_404(db, restaurant_id)
    attach_counts(db, [r])
    return r


def list_restaurants(
    db: Session,
    params: PageParams,
    *,
    q: str | None = None,
    cuisine_type: str | None = None,
    is_open: bool | None = None,
    owner_id: int | None = None,
    sort_by: str = "name",
    order: SortOrder = "asc",
) -> dict:
    filters = []
    if q:
        pat = like_pattern(q)
        filters.append(
            Restaurant.name.ilike(pat, escape="\\")
            | Restaurant.cuisine_type.ilike(pat, escape="\\")
            | Restaurant.description.ilike(pat, escape="\\")
        )
    if cuisine_type:
        filters.append(func.lower(Restaurant.cuisine_type) == cuisine_type.lower())
    if is_open is not None:
        filters.append(Restaurant.is_open == is_open)
    if owner_id is not None:
        filters.append(Restaurant.owner_id == owner_id)

    column = SORT_FIELDS[sort_by]
    direction = column.desc() if order == "desc" else column.asc()
    stmt = select(Restaurant).where(*filters).order_by(direction, Restaurant.id)
    count = select(func.count(Restaurant.id)).where(*filters)
    page = paginate(db, stmt, count, params)
    attach_counts(db, page["items"])
    return page


def list_cuisines(db: Session) -> list[str]:
    rows = db.scalars(select(Restaurant.cuisine_type).distinct().order_by(Restaurant.cuisine_type)).all()
    return list(rows)


def create_restaurant(db: Session, owner: User, data: RestaurantCreate) -> Restaurant:
    restaurant = Restaurant(owner_id=owner.id, **data.model_dump())
    db.add(restaurant)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise ConflictError("You already have a restaurant with this name")
    db.refresh(restaurant)
    attach_counts(db, [restaurant])
    return restaurant


def update_restaurant(db: Session, restaurant: Restaurant, data: RestaurantUpdate) -> Restaurant:
    required = {"name", "cuisine_type", "address", "is_open"}
    for field, value in data.model_dump(exclude_unset=True).items():
        if value is None and field in required:
            continue
        setattr(restaurant, field, value)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise ConflictError("You already have a restaurant with this name")
    db.refresh(restaurant)
    attach_counts(db, [restaurant])
    return restaurant


def delete_restaurant(db: Session, restaurant: Restaurant) -> None:
    if db.scalar(select(func.count(Order.id)).where(Order.restaurant_id == restaurant.id)):
        raise ConflictError("This restaurant has order history and can't be deleted. Mark it as closed instead.")
    image_urls = [restaurant.image_url] + list(
        db.scalars(select(MenuItem.image_url).where(MenuItem.restaurant_id == restaurant.id))
    )
    db.delete(restaurant)  # categories + items are removed by ON DELETE CASCADE
    db.commit()
    for url in image_urls:
        storage_service.delete_image(url)


def set_image(db: Session, restaurant: Restaurant, file: UploadFile) -> Restaurant:
    new_url = storage_service.save_image(file, "restaurants")
    old_url, restaurant.image_url = restaurant.image_url, new_url
    db.commit()
    db.refresh(restaurant)
    attach_counts(db, [restaurant])
    storage_service.delete_image(old_url)
    return restaurant
