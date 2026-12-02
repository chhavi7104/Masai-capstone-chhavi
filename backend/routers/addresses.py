from fastapi import APIRouter, Depends, Response, status
from sqlalchemy.orm import Session

from database import get_db
from middleware.auth import require_customer
from models import User
from schemas.address import AddressCreate, AddressOut, AddressUpdate
from services import address_service as svc

router = APIRouter(prefix="/addresses", tags=["Addresses"])


@router.get("", response_model=list[AddressOut])
def list_addresses(user: User = Depends(require_customer), db: Session = Depends(get_db)):
    return svc.list_addresses(db, user)


@router.post("", response_model=AddressOut, status_code=status.HTTP_201_CREATED)
def create_address(data: AddressCreate, user: User = Depends(require_customer), db: Session = Depends(get_db)):
    return svc.create_address(db, user, data)


@router.patch("/{address_id}", response_model=AddressOut)
def update_address(address_id: int, data: AddressUpdate, user: User = Depends(require_customer), db: Session = Depends(get_db)):
    return svc.update_address(db, user, address_id, data)


@router.delete("/{address_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_address(address_id: int, user: User = Depends(require_customer), db: Session = Depends(get_db)):
    svc.delete_address(db, user, address_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
