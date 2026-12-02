from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from database import get_db
from middleware.auth import get_current_user
from models import User
from schemas.common import Message, Page
from schemas.notification import NotificationOut, UnreadCount
from services import notification_service as svc
from utils.pagination import PageParams

router = APIRouter(prefix="/notifications", tags=["Notifications"])


@router.get("", response_model=Page[NotificationOut])
def list_notifications(params: PageParams = Depends(), unread_only: bool = Query(False), user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return svc.list_notifications(db, user, params, unread_only)


@router.get("/unread-count", response_model=UnreadCount)
def unread_count(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return {"unread": svc.unread_count(db, user)}


@router.post("/read-all", response_model=Message)
def read_all(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    n = svc.mark_all_read(db, user)
    return Message(message=f"{n} notification(s) marked as read")


@router.patch("/{notification_id}/read", response_model=NotificationOut)
def mark_read(notification_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return svc.mark_read(db, user, notification_id)
