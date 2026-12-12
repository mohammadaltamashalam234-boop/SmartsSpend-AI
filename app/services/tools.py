"""Safe, read-only tools. Used by (a) the AI assistant, (b) the MCP server, (c) OpenClaw summary.
Each tool receives an already-authenticated user_id and can never take a user id from the caller."""
from datetime import date

from sqlalchemy.orm import Session

from . import finance


def _period(year: int | None, month: int | None) -> tuple[int, int]:
    t = date.today()
    return year or t.year, month or t.month


def get_expense_summary(db: Session, user_id: int, year: int | None = None, month: int | None = None) -> dict:
    y, mo = _period(year, month)
    return finance.summary(db, user_id, y, mo)


def get_monthly_budget(db: Session, user_id: int, year: int | None = None, month: int | None = None) -> dict:
    y, mo = _period(year, month)
    items = finance.budgets_for_month(db, user_id, y, mo)
    return {"year": y, "month": mo, "budgets": items}


def get_category_breakdown(db: Session, user_id: int, year: int | None = None, month: int | None = None) -> dict:
    y, mo = _period(year, month)
    s, e = finance.month_bounds(y, mo)
    return {"year": y, "month": mo, "categories": finance.category_breakdown(db, user_id, s, e)}


TOOLS = {
    "get_expense_summary": get_expense_summary,
    "get_monthly_budget": get_monthly_budget,
    "get_category_breakdown": get_category_breakdown,
}
