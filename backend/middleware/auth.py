"""Authentication & role-based authorization dependencies."""
from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jose import JWTError
from sqlalchemy.orm import Session

from database import get_db
from models import User, UserRole
from utils.exceptions import ForbiddenError, UnauthorizedError
from utils.security import decode_access_token

bearer_scheme = HTTPBearer(auto_error=False, description="Paste the access_token from /auth/login")


def get_current_user(
    request: Request,
    creds: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> User:
    if creds is None or creds.scheme.lower() != "bearer":
        raise UnauthorizedError("Not authenticated")
    try:
        payload = decode_access_token(creds.credentials)
        user_id = int(payload["sub"])
    except (JWTError, ValueError, KeyError):
        raise UnauthorizedError("Invalid or expired token")

    # Always re-load the user: role changes and deactivation apply immediately,
    # and authorization never relies on the role claim inside the token.
    user = db.get(User, user_id)
    if user is None or not user.is_active:
        raise UnauthorizedError("Invalid or expired token")
    request.state.user_id = user.id  # picked up by the request logger
    return user


def require_roles(*roles: UserRole):
    """Dependency factory: allow only users holding one of `roles`."""
    allowed = set(roles)

    def checker(user: User = Depends(get_current_user)) -> User:
        if user.role not in allowed:
            raise ForbiddenError("You do not have permission to perform this action")
        return user

    return checker


require_owner = require_roles(UserRole.RESTAURANT_OWNER, UserRole.ADMIN)
require_admin = require_roles(UserRole.ADMIN)
require_customer = require_roles(UserRole.CUSTOMER)
require_partner = require_roles(UserRole.DELIVERY_PARTNER)
require_order_viewer = require_roles(UserRole.CUSTOMER, UserRole.RESTAURANT_OWNER, UserRole.ADMIN, UserRole.DELIVERY_PARTNER)
