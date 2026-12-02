from fastapi import UploadFile
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from models import User, UserRole
from schemas.user import PasswordChange, UserUpdate
from services import storage_service
from utils.exceptions import BadRequestError
from utils.pagination import PageParams, like_pattern, paginate
from utils.security import hash_password, verify_password


def update_profile(db: Session, user: User, data: UserUpdate) -> User:
    for field, value in data.model_dump(exclude_unset=True).items():
        if field == "full_name" and value is None:
            continue  # name is required; ignore explicit null
        setattr(user, field, value)
    db.commit()
    db.refresh(user)
    return user


def change_password(db: Session, user: User, data: PasswordChange) -> None:
    if not verify_password(data.current_password, user.hashed_password):
        raise BadRequestError("Current password is incorrect")
    if verify_password(data.new_password, user.hashed_password):
        raise BadRequestError("New password must be different from the current password")
    user.hashed_password = hash_password(data.new_password)
    db.commit()


def set_avatar(db: Session, user: User, file: UploadFile) -> User:
    new_url = storage_service.save_image(file, "avatars")
    old_url, user.profile_picture_url = user.profile_picture_url, new_url
    db.commit()
    db.refresh(user)
    storage_service.delete_image(old_url)
    return user


def remove_avatar(db: Session, user: User) -> User:
    old_url, user.profile_picture_url = user.profile_picture_url, None
    db.commit()
    db.refresh(user)
    storage_service.delete_image(old_url)
    return user


def list_users(db: Session, params: PageParams, q: str | None, role: UserRole | None) -> dict:
    filters = []
    if q:
        pat = like_pattern(q)
        filters.append(User.email.ilike(pat, escape="\\") | User.full_name.ilike(pat, escape="\\"))
    if role:
        filters.append(User.role == role)
    stmt = select(User).where(*filters).order_by(User.created_at.desc(), User.id.desc())
    count = select(func.count(User.id)).where(*filters)
    return paginate(db, stmt, count, params)
