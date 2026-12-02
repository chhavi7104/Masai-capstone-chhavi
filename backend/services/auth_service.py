from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from models import User
from schemas.user import TokenOut, UserLogin, UserOut, UserRegister
from utils.exceptions import ConflictError, UnauthorizedError
from utils.security import DUMMY_HASH, create_access_token, hash_password, verify_password


def get_user_by_email(db: Session, email: str) -> User | None:
    return db.scalar(select(User).where(User.email == email.lower()))


def register_user(db: Session, data: UserRegister) -> User:
    if get_user_by_email(db, data.email):
        raise ConflictError("An account with this email already exists")
    user = User(
        email=data.email,
        hashed_password=hash_password(data.password),
        full_name=data.full_name,
        phone=data.phone,
        role=data.role,
    )
    db.add(user)
    try:
        db.commit()
    except IntegrityError:  # concurrent signup with same email
        db.rollback()
        raise ConflictError("An account with this email already exists")
    db.refresh(user)
    return user


def authenticate(db: Session, data: UserLogin) -> User:
    user = get_user_by_email(db, data.email)
    # Always run one bcrypt comparison so response time doesn't reveal if the email exists.
    password_ok = verify_password(data.password, user.hashed_password if user else DUMMY_HASH)
    if not user or not password_ok or not user.is_active:
        raise UnauthorizedError("Incorrect email or password")
    return user


def build_token_response(user: User) -> TokenOut:
    token, expires_in = create_access_token(user.id, user.role.value)
    return TokenOut(access_token=token, expires_in=expires_in, user=UserOut.model_validate(user))
