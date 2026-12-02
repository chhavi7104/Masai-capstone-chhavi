from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, Query, Response, status as http
from sqlalchemy.orm import Session

from database import get_db
from middleware.auth import require_partner, require_roles
from models import OrderStatus, User, UserRole
from schemas.common import Page
from schemas.delivery import DeclineRequest, DeliveryOut, DeliveryStats, DeliveryStatusUpdate, PartnerOption
from services import delivery_service as svc
from utils.pagination import PageParams

router = APIRouter(prefix="/deliveries", tags=["Deliveries"])


@router.get("/partners", response_model=list[PartnerOption], dependencies=[Depends(require_roles(UserRole.RESTAURANT_OWNER, UserRole.ADMIN))])
def list_partners(db: Session = Depends(get_db)):
    """Restaurant owners: active delivery partners and their current workload (for assignment)."""
    return svc.list_partners(db)


@router.get("/stats", response_model=DeliveryStats)
def delivery_stats(user: User = Depends(require_partner), db: Session = Depends(get_db)):
    return svc.stats(db, user)


@router.get("", response_model=Page[DeliveryOut])
def list_deliveries(
    params: PageParams = Depends(),
    scope: Literal["assigned", "active", "completed", "all"] = Query("all", description="assigned = awaiting your acceptance; active = accepted, not delivered; completed = delivered; all = full history"),
    statuses: list[OrderStatus] | None = Query(None, alias="status"),
    date_from: date | None = None, date_to: date | None = None,
    q: str | None = Query(None, max_length=30),
    user: User = Depends(require_partner), db: Session = Depends(get_db),
):
    return svc.list_deliveries(db, user, params, scope=scope, statuses=statuses, date_from=date_from, date_to=date_to, q_text=q)


@router.get("/{order_id}", response_model=DeliveryOut)
def get_delivery(order_id: int, user: User = Depends(require_partner), db: Session = Depends(get_db)):
    """Pickup (restaurant) and drop-off (customer) details of one of YOUR deliveries."""
    return svc.get_delivery(db, user, order_id)


@router.post("/{order_id}/accept", response_model=DeliveryOut)
def accept_delivery(order_id: int, user: User = Depends(require_partner), db: Session = Depends(get_db)):
    return svc.accept(db, user, order_id)


@router.post("/{order_id}/decline", status_code=http.HTTP_204_NO_CONTENT)
def decline_delivery(order_id: int, data: DeclineRequest | None = None, user: User = Depends(require_partner), db: Session = Depends(get_db)):
    svc.decline(db, user, order_id, data.reason if data else None)
    return Response(status_code=http.HTTP_204_NO_CONTENT)


@router.patch("/{order_id}/status", response_model=DeliveryOut)
def update_delivery_status(order_id: int, data: DeliveryStatusUpdate, user: User = Depends(require_partner), db: Session = Depends(get_db)):
    """OUT_FOR_DELIVERY (pick up, order must be READY_FOR_PICKUP) then DELIVERED."""
    return svc.update_status(db, user, order_id, data.status)
