from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from database import get_db
from middleware.auth import get_current_user, require_customer, require_roles
from models import User, UserRole
from schemas.common import Page
from schemas.review import ReviewCreate, ReviewOut, ReviewSummary
from services import review_service as svc
from utils.pagination import PageParams

router = APIRouter(prefix="/reviews", tags=["Reviews"])
require_restaurant_side = require_roles(UserRole.RESTAURANT_OWNER, UserRole.ADMIN)


@router.post("", response_model=ReviewOut, status_code=status.HTTP_201_CREATED)
def create_review(data: ReviewCreate, user: User = Depends(require_customer), db: Session = Depends(get_db)):
    """Review a DELIVERED order (1-5 stars + optional comment). One review per order (409 on duplicates)."""
    return svc.create_review(db, user, data)


@router.get("/mine", response_model=Page[ReviewOut])
def my_reviews(params: PageParams = Depends(), user: User = Depends(require_customer), db: Session = Depends(get_db)):
    return svc.list_mine(db, user, params)


@router.get("/owner", response_model=Page[ReviewOut])
def owner_reviews(params: PageParams = Depends(), restaurant_id: int | None = Query(None, gt=0), rating: int | None = Query(None, ge=1, le=5),
                  user: User = Depends(require_restaurant_side), db: Session = Depends(get_db)):
    """Reviews across the owner's restaurants (optionally one restaurant / one star rating)."""
    return svc.list_for_owner(db, user, restaurant_id, rating, params)


@router.get("/summary", response_model=ReviewSummary)
def review_summary(restaurant_id: int = Query(..., gt=0), db: Session = Depends(get_db)):
    """Average rating + 1-5 star distribution for a restaurant (public)."""
    return svc.summary(db, None, restaurant_id)


@router.get("/owner/summary", response_model=ReviewSummary)
def owner_summary(restaurant_id: int | None = Query(None, gt=0), user: User = Depends(require_restaurant_side), db: Session = Depends(get_db)):
    """Average across all of the owner's restaurants, or one if restaurant_id is given."""
    return svc.summary(db, user, restaurant_id)


@router.get("", response_model=Page[ReviewOut])
def restaurant_reviews(restaurant_id: int = Query(..., gt=0), rating: int | None = Query(None, ge=1, le=5), params: PageParams = Depends(),
                       db: Session = Depends(get_db)):
    """Public reviews of one restaurant (reviewer shown as 'First L.')."""
    return svc.list_public(db, restaurant_id, rating, params)
