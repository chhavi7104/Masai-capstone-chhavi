from fastapi import Request, APIRouter, Depends, File, Query, UploadFile
from sqlalchemy.orm import Session

from config import settings
from database import get_db
from middleware.auth import get_current_user, require_admin
from models import User, UserRole
from schemas.common import Message, Page
from schemas.user import PasswordChange, UserOut, UserUpdate
from services import user_service
from utils.rate_limit import limiter
from utils.pagination import PageParams

router = APIRouter(prefix="/users", tags=["Users"])


@router.get("/me", response_model=UserOut)
def get_profile(user: User = Depends(get_current_user)):
    return user


@router.patch("/me", response_model=UserOut)
def update_profile(data: UserUpdate, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return user_service.update_profile(db, user, data)


@router.post("/me/avatar", response_model=UserOut)
@limiter.limit(settings.RATE_LIMIT_UPLOAD)
def upload_avatar(
    request: Request,
    file: UploadFile = File(..., description="JPEG, PNG or WebP, max 5 MB"),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return user_service.set_avatar(db, user, file)


@router.delete("/me/avatar", response_model=UserOut)
def delete_avatar(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return user_service.remove_avatar(db, user)


@router.post("/me/password", response_model=Message)
def change_password(data: PasswordChange, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    user_service.change_password(db, user, data)
    return Message(message="Password updated")


@router.get("", response_model=Page[UserOut], dependencies=[Depends(require_admin)])
def list_users(
    params: PageParams = Depends(),
    q: str | None = Query(None, max_length=100, description="Match email or name"),
    role: UserRole | None = None,
    db: Session = Depends(get_db),
):
    """ADMIN only."""
    return user_service.list_users(db, params, q, role)
