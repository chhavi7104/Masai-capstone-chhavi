from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from database import get_db
from middleware.auth import require_customer, require_roles
from models import RefundStatus, User, UserRole
from schemas.common import Page
from schemas.refund import RefundCreate, RefundOut, RefundReject
from services import refund_service as svc
from utils.pagination import PageParams

router = APIRouter(prefix="/refunds", tags=["Refunds"])
require_restaurant_side = require_roles(UserRole.RESTAURANT_OWNER, UserRole.ADMIN)
require_refund_viewer = require_roles(UserRole.CUSTOMER, UserRole.RESTAURANT_OWNER, UserRole.ADMIN)


@router.post("", response_model=RefundOut, status_code=status.HTTP_201_CREATED)
def request_refund(data: RefundCreate, user: User = Depends(require_customer), db: Session = Depends(get_db)):
    """Request a refund for a DELIVERED, paid order within the refund window. One request per order."""
    return svc.request_refund(db, user, data)


@router.get("", response_model=Page[RefundOut])
def list_refunds(params: PageParams = Depends(), status_: RefundStatus | None = Query(None, alias="status"),
                 restaurant_id: int | None = Query(None, gt=0), user: User = Depends(require_refund_viewer), db: Session = Depends(get_db)):
    """Customers: their requests. Owners: requests for their restaurants."""
    return svc.list_refunds(db, user, params, status_, restaurant_id)


@router.get("/{refund_id}", response_model=RefundOut)
def get_refund(refund_id: int, user: User = Depends(require_refund_viewer), db: Session = Depends(get_db)):
    return svc.get_refund(db, user, refund_id)


@router.post("/{refund_id}/approve", response_model=RefundOut)
def approve_refund(refund_id: int, user: User = Depends(require_restaurant_side), db: Session = Depends(get_db)):
    """Order -> REFUNDED, payment -> REFUNDED."""
    return svc.approve(db, user, refund_id)


@router.post("/{refund_id}/reject", response_model=RefundOut)
def reject_refund(refund_id: int, data: RefundReject, user: User = Depends(require_restaurant_side), db: Session = Depends(get_db)):
    """Reason required. The order goes back to DELIVERED."""
    return svc.reject(db, user, refund_id, data.reason)
