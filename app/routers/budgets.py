from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .. import models as m, schemas
from ..database import get_db
from ..deps import get_current_user
from ..services import alerts, finance

router = APIRouter(prefix="/api/budgets", tags=["Budgets"])


def _own(db: Session, user: m.User, budget_id: int) -> m.Budget:
    b = db.query(m.Budget).filter_by(id=budget_id, user_id=user.id).first()
    if not b:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Budget not found")
    return b


def _recheck(db: Session, user: m.User, b: m.Budget):
    """Budget created/raised after spending already happened must still alert."""
    s, e = finance.month_bounds(b.year, b.month)
    last = (db.query(m.Expense).filter(m.Expense.user_id == user.id, m.Expense.date >= s, m.Expense.date <= e)
            .order_by(m.Expense.date.desc(), m.Expense.id.desc()).first())
    if last:
        alerts.check_budgets_after_expense(db, user, last)


@router.post("", response_model=schemas.BudgetOut, status_code=status.HTTP_201_CREATED)
def create_budget(body: schemas.BudgetIn, user: m.User = Depends(get_current_user), db: Session = Depends(get_db)):
    if body.category_id is not None and not db.query(m.Category).filter_by(id=body.category_id, user_id=user.id).first():
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Unknown category")
    dup = db.query(m.Budget).filter_by(user_id=user.id, year=body.year, month=body.month,
                                       category_id=body.category_id).first()
    if dup:  # MySQL treats NULLs as distinct in unique indexes, so check explicitly
        raise HTTPException(status.HTTP_409_CONFLICT, "A budget for this period and category already exists")
    b = m.Budget(user_id=user.id, **body.model_dump())
    db.add(b)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "A budget for this period and category already exists")
    db.refresh(b)
    _recheck(db, user, b)
    return finance.budget_view(db, b)


@router.get("", response_model=list[schemas.BudgetOut])
def list_budgets(year: int | None = Query(None, ge=2000, le=2100), month: int | None = Query(None, ge=1, le=12),
                 user: m.User = Depends(get_current_user), db: Session = Depends(get_db)):
    today = date.today()
    return finance.budgets_for_month(db, user.id, year or today.year, month or today.month)


@router.put("/{budget_id}", response_model=schemas.BudgetOut)
def update_budget(budget_id: int, body: schemas.BudgetUpdate, user: m.User = Depends(get_current_user),
                  db: Session = Depends(get_db)):
    b = _own(db, user, budget_id)
    for k, v in body.model_dump(exclude_unset=True).items():
        if v is not None:
            setattr(b, k, v)
    db.commit()
    db.refresh(b)
    _recheck(db, user, b)
    return finance.budget_view(db, b)


@router.delete("/{budget_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_budget(budget_id: int, user: m.User = Depends(get_current_user), db: Session = Depends(get_db)):
    db.delete(_own(db, user, budget_id))
    db.commit()
