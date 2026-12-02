from typing import Literal

from fastapi import Request, APIRouter, Depends, File, Query, Response, UploadFile, status
from sqlalchemy.orm import Session

from config import settings
from database import get_db
from middleware.auth import require_owner
from models import User
from schemas.common import Page
from schemas.restaurant import RestaurantCreate, RestaurantOut, RestaurantUpdate
from services import restaurant_service as svc
from utils.rate_limit import limiter
from utils.pagination import PageParams, SortOrder

router = APIRouter(prefix="/restaurants", tags=["Restaurants"])


@router.get("", response_model=Page[RestaurantOut])
def list_restaurants(
    params: PageParams = Depends(),
    q: str | None = Query(None, max_length=100, description="Search name, cuisine, description"),
    cuisine_type: str | None = Query(None, max_length=60),
    is_open: bool | None = None,
    sort_by: Literal["name", "created_at", "cuisine_type"] = "name",
    order: SortOrder = "asc",
    db: Session = Depends(get_db),
):
    return svc.list_restaurants(
        db, params, q=q, cuisine_type=cuisine_type, is_open=is_open, sort_by=sort_by, order=order
    )


@router.get("/cuisines", response_model=list[str])
def list_cuisines(db: Session = Depends(get_db)):
    """Distinct cuisine types, for filter chips."""
    return svc.list_cuisines(db)


@router.get("/mine", response_model=list[RestaurantOut])
def my_restaurants(user: User = Depends(require_owner), db: Session = Depends(get_db)):
    page = svc.list_restaurants(db, PageParams(page=1, page_size=100), owner_id=user.id, sort_by="created_at", order="desc")
    return page["items"]


@router.get("/{restaurant_id}", response_model=RestaurantOut)
def get_restaurant(restaurant_id: int, db: Session = Depends(get_db)):
    return svc.get_detail(db, restaurant_id)


@router.post("", response_model=RestaurantOut, status_code=status.HTTP_201_CREATED)
def create_restaurant(data: RestaurantCreate, user: User = Depends(require_owner), db: Session = Depends(get_db)):
    return svc.create_restaurant(db, user, data)


@router.patch("/{restaurant_id}", response_model=RestaurantOut)
def update_restaurant(
    restaurant_id: int, data: RestaurantUpdate, user: User = Depends(require_owner), db: Session = Depends(get_db)
):
    restaurant = svc.get_or_404(db, restaurant_id)
    svc.assert_can_manage(restaurant, user)
    return svc.update_restaurant(db, restaurant, data)


@router.post("/{restaurant_id}/image", response_model=RestaurantOut)
@limiter.limit(settings.RATE_LIMIT_UPLOAD)
def upload_restaurant_image(
    request: Request,
    restaurant_id: int,
    file: UploadFile = File(..., description="JPEG, PNG or WebP, max 5 MB"),
    user: User = Depends(require_owner),
    db: Session = Depends(get_db),
):
    restaurant = svc.get_or_404(db, restaurant_id)
    svc.assert_can_manage(restaurant, user)
    return svc.set_image(db, restaurant, file)


@router.delete("/{restaurant_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_restaurant(restaurant_id: int, user: User = Depends(require_owner), db: Session = Depends(get_db)):
    restaurant = svc.get_or_404(db, restaurant_id)
    svc.assert_can_manage(restaurant, user)
    svc.delete_restaurant(db, restaurant)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
