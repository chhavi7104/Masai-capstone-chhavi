"""Create (or promote to) an ADMIN account. ADMIN can't be chosen at public registration.

    cd backend && python -m scripts.create_admin admin@campus.edu "Campus Admin"
"""
import getpass
import sys

from sqlalchemy import select

from database import SessionLocal, init_db
from models import User, UserRole
from schemas.user import validate_password_strength
from utils.security import hash_password


def main() -> None:
    if len(sys.argv) != 3:
        sys.exit('Usage: python -m scripts.create_admin <email> "<full name>"')
    email, name = sys.argv[1].strip().lower(), sys.argv[2].strip()
    password = getpass.getpass("Password: ")
    try:
        validate_password_strength(password)
    except ValueError as e:
        sys.exit(str(e))
    init_db()
    with SessionLocal() as db:
        user = db.scalar(select(User).where(User.email == email))
        if user:
            user.role, user.hashed_password, user.is_active = UserRole.ADMIN, hash_password(password), True
        else:
            db.add(User(email=email, full_name=name, hashed_password=hash_password(password), role=UserRole.ADMIN))
        db.commit()
    print(f"ADMIN ready: {email}")


if __name__ == "__main__":
    main()
