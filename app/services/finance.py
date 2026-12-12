"""Core financial calculations shared by REST routers, the AI assistant, MCP tools and n8n alerts.
Every function takes the authenticated user_id and filters on it (data isolation)."""
from calendar import monthrange
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import func
from sqlalchemy.orm import Session

from .. import models as m

ZERO = Decimal("0")


def month_bounds(year: int, month: int) -> tuple[date, date]:
    return date(year, month, 1), date(year, month, monthrange(year, month)[1])


def _sum(db: Session, model, user_id: int, start: date, end: date) -> Decimal:
    q = db.query(func.coalesce(func.sum(model.amount), 0)).filter(
        model.user_id == user_id, model.date >= start, model.date <= end)
    return Decimal(str(q.scalar() or 0))


def summary(db: Session, user_id: int, year: int, month: int) -> dict:
    s, e = month_bounds(year, month)
    inc, exp = _sum(db, m.Income, user_id, s, e), _sum(db, m.Expense, user_id, s, e)
    savings = inc - exp
    return {
        "year": year, "month": month,
        "total_income": float(inc), "total_expenses": float(exp),
        "remaining_balance": float(savings), "monthly_savings": float(max(savings, ZERO)),
        "savings_rate": round(float(savings / inc * 100), 1) if inc > 0 else 0.0,
        "transaction_count": db.query(m.Expense).filter(
            m.Expense.user_id == user_id, m.Expense.date >= s, m.Expense.date <= e).count(),
    }


def all_time_balance(db: Session, user_id: int) -> float:
    inc = db.query(func.coalesce(func.sum(m.Income.amount), 0)).filter(m.Income.user_id == user_id).scalar()
    exp = db.query(func.coalesce(func.sum(m.Expense.amount), 0)).filter(m.Expense.user_id == user_id).scalar()
    return float(Decimal(str(inc or 0)) - Decimal(str(exp or 0)))


def category_breakdown(db: Session, user_id: int, start: date, end: date) -> list[dict]:
    rows = (db.query(m.Category.id, m.Category.name, m.Category.color, func.sum(m.Expense.amount))
            .select_from(m.Expense)
            .outerjoin(m.Category, m.Expense.category_id == m.Category.id)
            .filter(m.Expense.user_id == user_id, m.Expense.date >= start, m.Expense.date <= end)
            .group_by(m.Category.id, m.Category.name, m.Category.color).all())
    total = sum(float(r[3]) for r in rows) or 0.0
    out = [{"category_id": r[0], "category": r[1] or "Uncategorized", "color": r[2] or "#94a3b8",
            "amount": float(r[3]), "percent": round(float(r[3]) / total * 100, 1) if total else 0.0}
           for r in rows]
    return sorted(out, key=lambda x: -x["amount"])


def monthly_trend(db: Session, user_id: int, year: int, month: int, months: int = 6) -> list[dict]:
    out = []
    y, mo = year, month
    seq = []
    for _ in range(months):
        seq.append((y, mo))
        mo -= 1
        if mo == 0:
            y, mo = y - 1, 12
    for y, mo in reversed(seq):
        s, e = month_bounds(y, mo)
        inc, exp = _sum(db, m.Income, user_id, s, e), _sum(db, m.Expense, user_id, s, e)
        out.append({"label": f"{y}-{mo:02d}", "income": float(inc), "expenses": float(exp),
                    "savings": float(inc - exp)})
    return out


def weekly_trend(db: Session, user_id: int, weeks: int = 8, today: date | None = None) -> list[dict]:
    today = today or date.today()
    start_this = today - timedelta(days=today.weekday())
    first = start_this - timedelta(weeks=weeks - 1)
    exp_rows = db.query(m.Expense.date, m.Expense.amount).filter(
        m.Expense.user_id == user_id, m.Expense.date >= first).all()
    inc_rows = db.query(m.Income.date, m.Income.amount).filter(
        m.Income.user_id == user_id, m.Income.date >= first).all()
    buckets: dict[date, dict] = {first + timedelta(weeks=i): {"income": 0.0, "expenses": 0.0} for i in range(weeks)}
    for d, a in exp_rows:
        k = d - timedelta(days=d.weekday())
        if k in buckets:
            buckets[k]["expenses"] += float(a)
    for d, a in inc_rows:
        k = d - timedelta(days=d.weekday())
        if k in buckets:
            buckets[k]["income"] += float(a)
    return [{"label": k.isoformat(), **v} for k, v in sorted(buckets.items())]


def recent_transactions(db: Session, user_id: int, limit: int = 8) -> list[dict]:
    exp = (db.query(m.Expense).filter(m.Expense.user_id == user_id)
           .order_by(m.Expense.date.desc(), m.Expense.id.desc()).limit(limit).all())
    inc = (db.query(m.Income).filter(m.Income.user_id == user_id)
           .order_by(m.Income.date.desc(), m.Income.id.desc()).limit(limit).all())
    items = [{"id": e.id, "type": "expense", "title": e.description, "amount": float(e.amount),
              "date": e.date.isoformat(), "category": e.category.name if e.category else "Uncategorized"} for e in exp]
    items += [{"id": i.id, "type": "income", "title": i.source, "amount": float(i.amount),
               "date": i.date.isoformat(), "category": "Income"} for i in inc]
    items.sort(key=lambda x: (x["date"], x["id"]), reverse=True)
    return items[:limit]


# ---------------- Budgets ----------------
def _status(percent: float, threshold: int) -> str:
    if percent >= 100:
        return "exceeded"
    if percent >= threshold:
        return "warning"
    return "ok"


def spent_for_budget(db: Session, b: m.Budget) -> Decimal:
    s, e = month_bounds(b.year, b.month)
    q = db.query(func.coalesce(func.sum(m.Expense.amount), 0)).filter(
        m.Expense.user_id == b.user_id, m.Expense.date >= s, m.Expense.date <= e)
    if b.category_id is not None:
        q = q.filter(m.Expense.category_id == b.category_id)
    return Decimal(str(q.scalar() or 0))


def budget_view(db: Session, b: m.Budget) -> dict:
    spent = spent_for_budget(db, b)
    amount = Decimal(b.amount)
    pct = float(spent / amount * 100) if amount > 0 else 0.0
    return {"id": b.id, "year": b.year, "month": b.month, "category_id": b.category_id,
            "category_name": b.category.name if b.category else None,
            "amount": float(amount), "alert_threshold": b.alert_threshold,
            "spent": float(spent), "remaining": float(amount - spent),
            "percent_used": round(pct, 1), "status": _status(pct, b.alert_threshold)}


def budgets_for_month(db: Session, user_id: int, year: int, month: int) -> list[dict]:
    bs = (db.query(m.Budget).filter(m.Budget.user_id == user_id, m.Budget.year == year, m.Budget.month == month)
          .order_by(m.Budget.category_id.is_(None).desc(), m.Budget.id).all())
    return [budget_view(db, b) for b in bs]
