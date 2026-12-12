import csv
import io
from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from .. import models as m
from ..database import get_db
from ..deps import get_current_user

router = APIRouter(prefix="/api/reports", tags=["Reports"])


def _safe(v) -> str:
    """Neutralise spreadsheet formula injection (=, +, -, @) in user-controlled text."""
    s = "" if v is None else str(v)
    return "'" + s if s[:1] in ("=", "+", "-", "@", "\t", "\r") else s


@router.get("/export.csv")
def export_csv(start_date: date, end_date: date, kind: str = Query("all", pattern="^(all|expense|income)$"),
               user: m.User = Depends(get_current_user), db: Session = Depends(get_db)):
    if end_date < start_date:
        raise HTTPException(422, "end_date must be on or after start_date")
    rows = []
    if kind in ("all", "expense"):
        for e in db.query(m.Expense).filter(m.Expense.user_id == user.id, m.Expense.date >= start_date,
                                            m.Expense.date <= end_date).order_by(m.Expense.date):
            rows.append([e.date.isoformat(), "expense", e.category.name if e.category else "Uncategorized",
                         e.description, f"{e.amount:.2f}", e.payment_method or ""])
    if kind in ("all", "income"):
        for i in db.query(m.Income).filter(m.Income.user_id == user.id, m.Income.date >= start_date,
                                           m.Income.date <= end_date).order_by(m.Income.date):
            rows.append([i.date.isoformat(), "income", "Income", i.source, f"{i.amount:.2f}", ""])
    rows.sort(key=lambda r: r[0])
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["date", "type", "category", "description", f"amount ({user.currency})", "payment_method"])
    for r in rows:
        w.writerow([r[0], r[1], _safe(r[2]), _safe(r[3]), r[4], _safe(r[5])])
    buf.seek(0)
    name = f"smartspend_{kind}_{start_date}_{end_date}.csv"
    return StreamingResponse(iter([buf.getvalue()]), media_type="text/csv",
                             headers={"Content-Disposition": f'attachment; filename="{name}"'})
