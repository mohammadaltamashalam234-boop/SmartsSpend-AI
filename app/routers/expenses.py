import math
from datetime import date
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func
from sqlalchemy.orm import Session

from .. import models as m, schemas
from ..database import get_db
from ..deps import get_current_user
from ..services import alerts

router = APIRouter(prefix="/api/expenses", tags=["Expenses"])


def _out(e: m.Expense) -> dict:
    d = schemas.ExpenseOut.model_validate(e).model_dump(mode="json")
    d["category_name"] = e.category.name if e.category else None
    return d


def _own(db: Session, user: m.User, expense_id: int) -> m.Expense:
    obj = db.query(m.Expense).filter_by(id=expense_id, user_id=user.id).first()
    if not obj:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Expense not found")
    return obj


def _check_category(db: Session, user: m.User, category_id: int | None):
    if category_id is not None and not db.query(m.Category).filter_by(id=category_id, user_id=user.id).first():
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Unknown category")


@router.post("", response_model=schemas.ExpenseOut, status_code=status.HTTP_201_CREATED)
def create_expense(body: schemas.ExpenseIn, user: m.User = Depends(get_current_user), db: Session = Depends(get_db)):
    _check_category(db, user, body.category_id)
    obj = m.Expense(user_id=user.id, **body.model_dump())
    db.add(obj)
    db.commit()
    db.refresh(obj)
    alerts.check_budgets_after_expense(db, user, obj)
    return _out(obj)


@router.get("", response_model=schemas.Page)
def list_expenses(page: int = Query(1, ge=1), page_size: int = Query(10, ge=1, le=100),
                  search: str | None = Query(None, max_length=100), category_id: int | None = None,
                  start_date: date | None = None, end_date: date | None = None,
                  min_amount: Decimal | None = Query(None, ge=0), max_amount: Decimal | None = Query(None, ge=0),
                  sort: str = Query("date_desc", pattern="^(date_desc|date_asc|amount_desc|amount_asc)$"),
                  user: m.User = Depends(get_current_user), db: Session = Depends(get_db)):
    q = db.query(m.Expense).filter(m.Expense.user_id == user.id)
    if search:
        q = q.filter(m.Expense.description.ilike(f"%{search}%"))
    if category_id is not None:
        q = q.filter(m.Expense.category_id == category_id)
    if start_date:
        q = q.filter(m.Expense.date >= start_date)
    if end_date:
        q = q.filter(m.Expense.date <= end_date)
    if min_amount is not None:
        q = q.filter(m.Expense.amount >= min_amount)
    if max_amount is not None:
        q = q.filter(m.Expense.amount <= max_amount)
    total = q.count()
    total_amount = q.with_entities(func.coalesce(func.sum(m.Expense.amount), 0)).scalar()
    order = {"date_desc": (m.Expense.date.desc(), m.Expense.id.desc()), "date_asc": (m.Expense.date.asc(), m.Expense.id.asc()),
             "amount_desc": (m.Expense.amount.desc(),), "amount_asc": (m.Expense.amount.asc(),)}[sort]
    rows = q.order_by(*order).offset((page - 1) * page_size).limit(page_size).all()
    return {"items": [_out(r) for r in rows], "total": total, "page": page, "page_size": page_size,
            "pages": max(1, math.ceil(total / page_size)), "total_amount": float(total_amount or 0)}


@router.get("/{expense_id}", response_model=schemas.ExpenseOut)
def get_expense(expense_id: int, user: m.User = Depends(get_current_user), db: Session = Depends(get_db)):
    return _out(_own(db, user, expense_id))


@router.put("/{expense_id}", response_model=schemas.ExpenseOut)
def update_expense(expense_id: int, body: schemas.ExpenseUpdate, user: m.User = Depends(get_current_user),
                   db: Session = Depends(get_db)):
    obj = _own(db, user, expense_id)
    data = body.model_dump(exclude_unset=True)
    if "category_id" in data:
        _check_category(db, user, data["category_id"])
    for k, v in data.items():
        if v is not None or k in ("category_id", "payment_method"):
            setattr(obj, k, v)
    db.commit()
    db.refresh(obj)
    alerts.check_budgets_after_expense(db, user, obj)
    return _out(obj)


@router.delete("/{expense_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_expense(expense_id: int, user: m.User = Depends(get_current_user), db: Session = Depends(get_db)):
    db.delete(_own(db, user, expense_id))
    db.commit()
