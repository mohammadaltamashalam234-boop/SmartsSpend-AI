from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .. import models as m, schemas
from ..database import get_db
from ..deps import get_current_user

router = APIRouter(prefix="/api/categories", tags=["Categories"])


@router.get("", response_model=list[schemas.CategoryOut])
def list_categories(user: m.User = Depends(get_current_user), db: Session = Depends(get_db)):
    return db.query(m.Category).filter(m.Category.user_id == user.id).order_by(m.Category.name).all()


@router.post("", response_model=schemas.CategoryOut, status_code=status.HTTP_201_CREATED)
def create_category(body: schemas.CategoryIn, user: m.User = Depends(get_current_user), db: Session = Depends(get_db)):
    c = m.Category(user_id=user.id, **body.model_dump())
    db.add(c)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "Category already exists")
    db.refresh(c)
    return c


@router.delete("/{category_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_category(category_id: int, user: m.User = Depends(get_current_user), db: Session = Depends(get_db)):
    c = db.query(m.Category).filter_by(id=category_id, user_id=user.id).first()
    if not c:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Category not found")
    db.delete(c)
    db.commit()
