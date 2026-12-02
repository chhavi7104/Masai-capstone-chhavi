from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from models import MenuCategory, User
from schemas.category import CategoryCreate, CategoryUpdate
from services import restaurant_service
from utils.exceptions import ConflictError, NotFoundError


def get_or_404(db: Session, category_id: int) -> MenuCategory:
    category = db.get(MenuCategory, category_id)
    if category is None:
        raise NotFoundError("Category not found")
    return category


def list_categories(db: Session, restaurant_id: int) -> list[MenuCategory]:
    restaurant_service.get_or_404(db, restaurant_id)
    return list(
        db.scalars(
            select(MenuCategory)
            .where(MenuCategory.restaurant_id == restaurant_id)
            .order_by(MenuCategory.display_order, MenuCategory.name)
        )
    )


def create_category(db: Session, user: User, data: CategoryCreate) -> MenuCategory:
    restaurant = restaurant_service.get_or_404(db, data.restaurant_id)
    restaurant_service.assert_can_manage(restaurant, user)
    category = MenuCategory(**data.model_dump())
    db.add(category)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise ConflictError("This restaurant already has a category with that name")
    db.refresh(category)
    return category


def update_category(db: Session, user: User, category_id: int, data: CategoryUpdate) -> MenuCategory:
    category = get_or_404(db, category_id)
    restaurant_service.assert_can_manage(restaurant_service.get_or_404(db, category.restaurant_id), user)
    for field, value in data.model_dump(exclude_unset=True).items():
        if value is None and field in {"name", "display_order"}:
            continue
        setattr(category, field, value)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise ConflictError("This restaurant already has a category with that name")
    db.refresh(category)
    return category


def delete_category(db: Session, user: User, category_id: int) -> None:
    category = get_or_404(db, category_id)
    restaurant_service.assert_can_manage(restaurant_service.get_or_404(db, category.restaurant_id), user)
    db.delete(category)  # items keep existing: category_id becomes NULL (ON DELETE SET NULL)
    db.commit()
