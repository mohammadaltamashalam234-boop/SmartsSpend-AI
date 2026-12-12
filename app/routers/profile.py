from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from .. import models as m, schemas
from ..database import get_db
from ..deps import get_current_user
from ..security import hash_password, verify_password

router = APIRouter(prefix="/api/profile", tags=["Profile & Settings"])


@router.get("", response_model=schemas.UserOut)
def get_profile(user: m.User = Depends(get_current_user)):
    return user


@router.put("", response_model=schemas.UserOut)
def update_profile(body: schemas.ProfileUpdate, user: m.User = Depends(get_current_user),
                   db: Session = Depends(get_db)):
    for k, v in body.model_dump(exclude_unset=True).items():
        if v is not None:
            setattr(user, k, v)
    db.commit()
    db.refresh(user)
    return user


@router.post("/change-password", status_code=status.HTTP_204_NO_CONTENT)
def change_password(body: schemas.PasswordChange, user: m.User = Depends(get_current_user),
                    db: Session = Depends(get_db)):
    if not verify_password(body.current_password, user.password_hash):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Current password is incorrect")
    user.password_hash = hash_password(body.new_password)
    db.commit()


@router.delete("", status_code=status.HTTP_204_NO_CONTENT)
def delete_account(user: m.User = Depends(get_current_user), db: Session = Depends(get_db)):
    db.delete(user)  # cascades to every owned record
    db.commit()
