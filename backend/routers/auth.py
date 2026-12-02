from fastapi import APIRouter, Depends, Request, Response, status
from sqlalchemy.orm import Session

from config import settings
from database import get_db
from middleware.auth import get_current_user
from models import User
from schemas.user import TokenOut, UserLogin, UserOut, UserRegister
from services import auth_service
from utils.rate_limit import limiter

router = APIRouter(prefix="/auth", tags=["Auth"])


@router.post("/register", response_model=TokenOut, status_code=status.HTTP_201_CREATED)
@limiter.limit(settings.RATE_LIMIT_REGISTER)
def register(request: Request, data: UserRegister, db: Session = Depends(get_db)):
    """Create an account (CUSTOMER, RESTAURANT_OWNER or DELIVERY_PARTNER) and sign in."""
    user = auth_service.register_user(db, data)
    return auth_service.build_token_response(user)


@router.post("/login", response_model=TokenOut)
@limiter.limit(settings.RATE_LIMIT_LOGIN)
def login(request: Request, data: UserLogin, db: Session = Depends(get_db)):
    user = auth_service.authenticate(db, data)
    return auth_service.build_token_response(user)


@router.get("/me", response_model=UserOut)
def me(user: User = Depends(get_current_user)):
    """Validate the current token and return its user."""
    return user


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(_: User = Depends(get_current_user)):
    """Tokens are stateless; the client discards its token. Authenticated so a bad
    token is reported, and a hook exists for a server-side denylist later."""
    return Response(status_code=status.HTTP_204_NO_CONTENT)
