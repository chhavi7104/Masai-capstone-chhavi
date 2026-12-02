from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, Query, Request, status as http
from sqlalchemy.orm import Session

from config import settings
from database import get_db
from middleware.auth import get_current_user, require_customer, require_roles
from models import OrderStatus, PaymentStatus, User, UserRole
from schemas.common import Page
from schemas.order import (
    AssignRequest, CancelRequest, OrderCreate, OrderDetailOut, OrderStatsOut, OrderSummaryOut, StatusUpdate,
)
from services import order_service as svc
from utils.pagination import PageParams, SortOrder
from utils.rate_limit import limiter

router = APIRouter(prefix="/orders", tags=["Orders"])
require_restaurant_side = require_roles(UserRole.RESTAURANT_OWNER, UserRole.ADMIN)
require_not_partner = require_roles(UserRole.CUSTOMER, UserRole.RESTAURANT_OWNER, UserRole.ADMIN)


@router.post("", response_model=OrderDetailOut, status_code=http.HTTP_201_CREATED)
@limiter.limit(settings.RATE_LIMIT_ORDER)
def place_order(request: Request, data: OrderCreate, user: User = Depends(require_customer), db: Session = Depends(get_db)):
    """Create an order from the current cart. Prices/availability are re-validated server-side;
    the cart is emptied. The order starts PENDING with payment_status PENDING: pay it via /payments."""
    return svc.detail(svc.create_order(db, user, data), user)


@router.get("", response_model=Page[OrderSummaryOut])
def list_orders(
    params: PageParams = Depends(),
    statuses: list[OrderStatus] | None = Query(None, alias="status", description="Repeat to filter by several statuses"),
    payment_status: PaymentStatus | None = None,
    restaurant_id: int | None = Query(None, gt=0),
    q: str | None = Query(None, max_length=60, description="Order number, or customer/restaurant name"),
    date_from: date | None = Query(None, description="Inclusive, YYYY-MM-DD (campus timezone)"),
    date_to: date | None = Query(None, description="Inclusive, YYYY-MM-DD"),
    sort_by: Literal["created_at", "total_amount"] = "created_at",
    order: SortOrder = "desc",
    user: User = Depends(require_not_partner),
    db: Session = Depends(get_db),
):
    """Customers: their own orders. Restaurant owners: paid orders of their restaurants. Admin: all."""
    return svc.list_orders(db, user, params, statuses=statuses, payment_status=payment_status, restaurant_id=restaurant_id,
                           q_text=q, date_from=date_from, date_to=date_to, sort_by=sort_by, order=order)


@router.get("/stats", response_model=OrderStatsOut)
def order_stats(restaurant_id: int | None = Query(None, gt=0), date_from: date | None = None, date_to: date | None = None,
                user: User = Depends(require_not_partner), db: Session = Depends(get_db)):
    return svc.stats(db, user, restaurant_id, date_from, date_to)


@router.get("/{order_id}", response_model=OrderDetailOut)
def get_order(order_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Details + tracking timeline. Visible to the customer, the restaurant's owner (once paid),
    the assigned delivery partner, and admins. Anyone else gets 404."""
    return svc.detail(svc.get_accessible(db, user, order_id), user)


@router.post("/{order_id}/cancel", response_model=OrderDetailOut)
def cancel_order(order_id: int, data: CancelRequest | None = None, user: User = Depends(require_customer), db: Session = Depends(get_db)):
    """Customer cancellation: only while PENDING or ACCEPTED. A paid order is refunded automatically."""
    return svc.detail(svc.cancel_order(db, user, order_id, data.reason if data else None), user)


@router.patch("/{order_id}/status", response_model=OrderDetailOut)
def update_status(order_id: int, data: StatusUpdate, user: User = Depends(require_restaurant_side), db: Session = Depends(get_db)):
    """Restaurant-controlled transitions: ACCEPTED, REJECTED (reason required), PREPARING, READY_FOR_PICKUP.
    Customers and delivery partners get 403."""
    return svc.detail(svc.owner_update_status(db, user, order_id, data.status, data.reason), user)


@router.post("/{order_id}/assign", response_model=OrderDetailOut)
def assign_delivery_partner(order_id: int, data: AssignRequest | None = None, user: User = Depends(require_restaurant_side), db: Session = Depends(get_db)):
    """Assign a partner to an accepted order (omit delivery_partner_id to auto-pick the least busy one)."""
    return svc.detail(svc.assign_partner(db, user, order_id, data.delivery_partner_id if data else None), user)
