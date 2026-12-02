from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from config import settings
from database import get_db
from middleware.auth import require_customer
from models import User
from schemas.payment import PayRequest, PayResult, PaymentOut
from services import payment_service as svc
from utils.rate_limit import limiter

router = APIRouter(prefix="/payments", tags=["Payments (dummy gateway)"])


@router.post("/orders/{order_id}/pay", response_model=PayResult)
@limiter.limit(settings.RATE_LIMIT_PAYMENT)
def pay_order(request: Request, order_id: int, data: PayRequest, user: User = Depends(require_customer), db: Session = Depends(get_db)):
    """DUMMY payment: `outcome` SUCCESS or FAILURE simulates the bank. A failed attempt can be retried.
    Success marks the order paid and makes it visible to the restaurant."""
    return svc.pay(db, user, order_id, data)


@router.get("/orders/{order_id}", response_model=list[PaymentOut])
def payment_attempts(order_id: int, user: User = Depends(require_customer), db: Session = Depends(get_db)):
    return svc.list_for_order(db, user, order_id)
