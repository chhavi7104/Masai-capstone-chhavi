from decimal import Decimal

from fastapi import UploadFile
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from models import MenuCategory, MenuItem, User
from schemas.menu import MenuItemCreate, MenuItemUpdate
from services import restaurant_service, storage_service
from utils.exceptions import BadRequestError, ConflictError, NotFoundError
from utils.pagination import PageParams, SortOrder, like_pattern, paginate

SORT_FIELDS = {"name": MenuItem.name, "price": MenuItem.price, "created_at": MenuItem.created_at}
_EAGER = (joinedload(MenuItem.restaurant), joinedload(MenuItem.category))


def get_or_404(db: Session, item_id: int) -> MenuItem:
    item = db.scalar(select(MenuItem).options(*_EAGER).where(MenuItem.id == item_id))
    if item is None:
        raise NotFoundError("Menu item not found")
    return item


def _validate_category(db: Session, restaurant_id: int, category_id: int | None) -> None:
    if category_id is None:
        return
    category = db.get(MenuCategory, category_id)
    if category is None or category.restaurant_id != restaurant_id:
        raise BadRequestError("Category does not belong to this restaurant")


def list_items(
    db: Session,
    params: PageParams,
    *,
    q: str | None,
    restaurant_id: int | None,
    category_id: int | None,
    min_price: Decimal | None,
    max_price: Decimal | None,
    is_available: bool | None,
    is_vegetarian: bool | None,
    sort_by: str,
    order: SortOrder,
) -> dict:
    if min_price is not None and max_price is not None and min_price > max_price:
        raise BadRequestError("min_price cannot be greater than max_price")

    filters = []
    if q:
        pat = like_pattern(q)
        filters.append(MenuItem.name.ilike(pat, escape="\\") | MenuItem.description.ilike(pat, escape="\\"))
    if restaurant_id is not None:
        filters.append(MenuItem.restaurant_id == restaurant_id)
    if category_id is not None:
        filters.append(MenuItem.category_id == category_id)
    if min_price is not None:
        filters.append(MenuItem.price >= min_price)
    if max_price is not None:
        filters.append(MenuItem.price <= max_price)
    if is_available is not None:
        filters.append(MenuItem.is_available == is_available)
    if is_vegetarian is not None:
        filters.append(MenuItem.is_vegetarian == is_vegetarian)

    column = SORT_FIELDS[sort_by]
    direction = column.desc() if order == "desc" else column.asc()
    stmt = select(MenuItem).options(*_EAGER).where(*filters).order_by(direction, MenuItem.id)
    count = select(func.count(MenuItem.id)).where(*filters)
    return paginate(db, stmt, count, params)


def create_item(db: Session, user: User, data: MenuItemCreate) -> MenuItem:
    restaurant = restaurant_service.get_or_404(db, data.restaurant_id)
    restaurant_service.assert_can_manage(restaurant, user)
    _validate_category(db, restaurant.id, data.category_id)
    item = MenuItem(**data.model_dump())
    db.add(item)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise ConflictError("This restaurant already has a menu item with that name")
    return get_or_404(db, item.id)


def _load_managed(db: Session, user: User, item_id: int) -> MenuItem:
    item = get_or_404(db, item_id)
    restaurant_service.assert_can_manage(item.restaurant, user)
    return item


def update_item(db: Session, user: User, item_id: int, data: MenuItemUpdate) -> MenuItem:
    item = _load_managed(db, user, item_id)
    changes = data.model_dump(exclude_unset=True)
    if "category_id" in changes:
        _validate_category(db, item.restaurant_id, changes["category_id"])  # None = uncategorized
    for field, value in changes.items():
        if value is None and field in {"name", "price", "is_available", "is_vegetarian"}:
            continue
        setattr(item, field, value)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise ConflictError("This restaurant already has a menu item with that name")
    db.expire(item)  # relationships (category) may have changed
    return get_or_404(db, item_id)


def set_availability(db: Session, user: User, item_id: int, is_available: bool) -> MenuItem:
    item = _load_managed(db, user, item_id)
    item.is_available = is_available
    db.commit()
    return get_or_404(db, item_id)


def delete_item(db: Session, user: User, item_id: int) -> None:
    item = _load_managed(db, user, item_id)
    image_url = item.image_url
    db.delete(item)
    db.commit()
    storage_service.delete_image(image_url)


def set_image(db: Session, user: User, item_id: int, file: UploadFile) -> MenuItem:
    item = _load_managed(db, user, item_id)
    new_url = storage_service.save_image(file, "food")
    old_url, item.image_url = item.image_url, new_url
    db.commit()
    storage_service.delete_image(old_url)
    return get_or_404(db, item_id)
