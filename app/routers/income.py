import math
from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func
from sqlalchemy.orm import Session

from .. import models as m, schemas
from ..database import get_db
from ..deps import get_current_user

router = APIRouter(prefix="/api/income", tags=["Income"])


def _own(db: Session, user: m.User, income_id: int) -> m.Income:
    obj = db.query(m.Income).filter_by(id=income_id, user_id=user.id).first()
    if not obj:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Income record not found")
    return obj


@router.post("", response_model=schemas.IncomeOut, status_code=status.HTTP_201_CREATED)
def create_income(body: schemas.IncomeIn, user: m.User = Depends(get_current_user), db: Session = Depends(get_db)):
    obj = m.Income(user_id=user.id, **body.model_dump())
    db.add(obj)
    db.commit()
    db.refresh(obj)
    return obj


@router.get("", response_model=schemas.Page)
def list_income(page: int = Query(1, ge=1), page_size: int = Query(10, ge=1, le=100),
                search: str | None = Query(None, max_length=100), start_date: date | None = None,
                end_date: date | None = None, user: m.User = Depends(get_current_user),
                db: Session = Depends(get_db)):
    q = db.query(m.Income).filter(m.Income.user_id == user.id)
    if search:
        like = f"%{search}%"
        q = q.filter(m.Income.source.ilike(like) | m.Income.description.ilike(like))
    if start_date:
        q = q.filter(m.Income.date >= start_date)
    if end_date:
        q = q.filter(m.Income.date <= end_date)
    total = q.count()
    total_amount = q.with_entities(func.coalesce(func.sum(m.Income.amount), 0)).scalar()
    rows = q.order_by(m.Income.date.desc(), m.Income.id.desc()).offset((page - 1) * page_size).limit(page_size).all()
    return {"items": [schemas.IncomeOut.model_validate(r).model_dump(mode="json") for r in rows], "total": total,
            "page": page, "page_size": page_size, "pages": max(1, math.ceil(total / page_size)),
            "total_amount": float(total_amount or 0)}


@router.get("/{income_id}", response_model=schemas.IncomeOut)
def get_income(income_id: int, user: m.User = Depends(get_current_user), db: Session = Depends(get_db)):
    return _own(db, user, income_id)


@router.put("/{income_id}", response_model=schemas.IncomeOut)
def update_income(income_id: int, body: schemas.IncomeUpdate, user: m.User = Depends(get_current_user),
                  db: Session = Depends(get_db)):
    obj = _own(db, user, income_id)
    for k, v in body.model_dump(exclude_unset=True).items():
        if v is not None or k == "description":
            setattr(obj, k, v)
    db.commit()
    db.refresh(obj)
    return obj


@router.delete("/{income_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_income(income_id: int, user: m.User = Depends(get_current_user), db: Session = Depends(get_db)):
    db.delete(_own(db, user, income_id))
    db.commit()
