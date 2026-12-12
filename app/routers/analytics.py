from datetime import date

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from .. import models as m
from ..database import get_db
from ..deps import get_current_user
from ..services import finance

router = APIRouter(prefix="/api/analytics", tags=["Dashboard & Analytics"])


def _ym(year, month):
    t = date.today()
    return year or t.year, month or t.month


@router.get("/dashboard")
def dashboard(year: int | None = Query(None, ge=2000, le=2100), month: int | None = Query(None, ge=1, le=12),
              user: m.User = Depends(get_current_user), db: Session = Depends(get_db)):
    y, mo = _ym(year, month)
    s, e = finance.month_bounds(y, mo)
    unread = db.query(m.Notification).filter_by(user_id=user.id, is_read=False).count()
    return {"summary": finance.summary(db, user.id, y, mo),
            "all_time_balance": finance.all_time_balance(db, user.id),
            "category_breakdown": finance.category_breakdown(db, user.id, s, e),
            "monthly_trend": finance.monthly_trend(db, user.id, y, mo, 6),
            "budgets": finance.budgets_for_month(db, user.id, y, mo),
            "recent_transactions": finance.recent_transactions(db, user.id, 8),
            "unread_notifications": unread, "currency": user.currency}


@router.get("/categories")
def categories(start_date: date, end_date: date, user: m.User = Depends(get_current_user),
               db: Session = Depends(get_db)):
    return finance.category_breakdown(db, user.id, start_date, end_date)


@router.get("/monthly")
def monthly(months: int = Query(6, ge=1, le=24), year: int | None = None, month: int | None = None,
            user: m.User = Depends(get_current_user), db: Session = Depends(get_db)):
    y, mo = _ym(year, month)
    return finance.monthly_trend(db, user.id, y, mo, months)


@router.get("/weekly")
def weekly(weeks: int = Query(8, ge=1, le=26), user: m.User = Depends(get_current_user),
           db: Session = Depends(get_db)):
    return finance.weekly_trend(db, user.id, weeks)
