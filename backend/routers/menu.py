from decimal import Decimal
from typing import Literal

from fastapi import Request, APIRouter, Depends, File, Query, Response, UploadFile, status
from sqlalchemy.orm import Session

from config import settings
from database import get_db
from middleware.auth import require_owner
from models import User
from schemas.common import Page
from schemas.menu import AvailabilityUpdate, MenuItemCreate, MenuItemOut, MenuItemUpdate
from services import menu_service as svc
from utils.rate_limit import limiter
from utils.pagination import PageParams, SortOrder

router = APIRouter(prefix="/menu", tags=["Menu"])


@router.get("", response_model=Page[MenuItemOut])
def list_menu_items(
    params: PageParams = Depends(),
    q: str | None = Query(None, max_length=100, description="Search item name/description"),
    restaurant_id: int | None = Query(None, gt=0),
    category_id: int | None = Query(None, gt=0),
    min_price: Decimal | None = Query(None, ge=0),
    max_price: Decimal | None = Query(None, ge=0),
    is_available: bool | None = None,
    is_vegetarian: bool | None = None,
    sort_by: Literal["name", "price", "created_at"] = "name",
    order: SortOrder = "asc",
    db: Session = Depends(get_db),
):
    return svc.list_items(
        db, params, q=q, restaurant_id=restaurant_id, category_id=category_id,
        min_price=min_price, max_price=max_price, is_available=is_available,
        is_vegetarian=is_vegetarian, sort_by=sort_by, order=order,
    )


@router.get("/{item_id}", response_model=MenuItemOut)
def get_menu_item(item_id: int, db: Session = Depends(get_db)):
    return svc.get_or_404(db, item_id)


@router.post("", response_model=MenuItemOut, status_code=status.HTTP_201_CREATED)
def create_menu_item(data: MenuItemCreate, user: User = Depends(require_owner), db: Session = Depends(get_db)):
    return svc.create_item(db, user, data)


@router.patch("/{item_id}", response_model=MenuItemOut)
def update_menu_item(
    item_id: int, data: MenuItemUpdate, user: User = Depends(require_owner), db: Session = Depends(get_db)
):
    return svc.update_item(db, user, item_id, data)


@router.patch("/{item_id}/availability", response_model=MenuItemOut)
def set_availability(
    item_id: int, data: AvailabilityUpdate, user: User = Depends(require_owner), db: Session = Depends(get_db)
):
    return svc.set_availability(db, user, item_id, data.is_available)


@router.post("/{item_id}/image", response_model=MenuItemOut)
@limiter.limit(settings.RATE_LIMIT_UPLOAD)
def upload_menu_item_image(
    request: Request,
    item_id: int,
    file: UploadFile = File(..., description="JPEG, PNG or WebP, max 5 MB"),
    user: User = Depends(require_owner),
    db: Session = Depends(get_db),
):
    return svc.set_image(db, user, item_id, file)


@router.delete("/{item_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_menu_item(item_id: int, user: User = Depends(require_owner), db: Session = Depends(get_db)):
    svc.delete_item(db, user, item_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
