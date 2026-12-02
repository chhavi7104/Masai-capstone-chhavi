from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.orm import Session

from database import get_db
from middleware.auth import require_owner
from models import User
from schemas.category import CategoryCreate, CategoryOut, CategoryUpdate
from services import category_service as svc

router = APIRouter(prefix="/categories", tags=["Categories"])


@router.get("", response_model=list[CategoryOut])
def list_categories(restaurant_id: int = Query(..., gt=0), db: Session = Depends(get_db)):
    """Public: categories of one restaurant, in display order."""
    return svc.list_categories(db, restaurant_id)


@router.post("", response_model=CategoryOut, status_code=status.HTTP_201_CREATED)
def create_category(data: CategoryCreate, user: User = Depends(require_owner), db: Session = Depends(get_db)):
    return svc.create_category(db, user, data)


@router.patch("/{category_id}", response_model=CategoryOut)
def update_category(
    category_id: int, data: CategoryUpdate, user: User = Depends(require_owner), db: Session = Depends(get_db)
):
    return svc.update_category(db, user, category_id, data)


@router.delete("/{category_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_category(category_id: int, user: User = Depends(require_owner), db: Session = Depends(get_db)):
    svc.delete_category(db, user, category_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
