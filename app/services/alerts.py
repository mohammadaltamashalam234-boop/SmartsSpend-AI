"""Budget threshold alerts: creates in-app notifications and (optionally) calls the n8n webhook."""
import logging

import httpx
from sqlalchemy.orm import Session

from .. import models as m
from ..config import get_settings
from . import finance

log = logging.getLogger("smartspend.alerts")


def build_payload(user: m.User, view: dict, level: str) -> dict:
    return {
        "event": "budget_threshold",
        "level": level,
        "user": {"id": user.id, "name": user.full_name, "email": user.email, "currency": user.currency},
        "budget": {"id": view["id"], "scope": view["category_name"] or "Overall monthly budget",
                   "period": f"{view['year']}-{view['month']:02d}", "limit": view["amount"],
                   "spent": view["spent"], "percent_used": view["percent_used"],
                   "threshold": view["alert_threshold"]},
        "message": (f"{'Budget exceeded' if level == 'exceeded' else 'Budget warning'}: "
                    f"{view['category_name'] or 'Overall'} is at {view['percent_used']}% "
                    f"({user.currency} {view['spent']:.2f} of {view['amount']:.2f})."),
    }


def send_n8n(payload: dict) -> bool:
    """POST to the configured n8n webhook. Never raises: alerting must not break expense saving."""
    s = get_settings()
    if not s.n8n_webhook_url:
        return False
    headers = {"X-SmartSpend-Secret": s.n8n_webhook_secret} if s.n8n_webhook_secret else {}
    try:
        r = httpx.post(s.n8n_webhook_url, json=payload, headers=headers, timeout=5.0)
        r.raise_for_status()
        return True
    except Exception as exc:  # noqa: BLE001
        log.warning("n8n webhook failed: %s", exc)
        return False


def check_budgets_after_expense(db: Session, user: m.User, expense: m.Expense) -> list[m.Notification]:
    """Re-evaluate the overall + category budget of the expense's month; notify once per level/budget."""
    created: list[m.Notification] = []
    q = db.query(m.Budget).filter(m.Budget.user_id == user.id, m.Budget.year == expense.date.year,
                                  m.Budget.month == expense.date.month)
    for b in q.all():
        if b.category_id is not None and b.category_id != expense.category_id:
            continue
        v = finance.budget_view(db, b)
        if v["status"] == "ok":
            continue
        level = v["status"]
        already = db.query(m.Notification).filter_by(user_id=user.id, budget_id=b.id, level=level).first()
        if already:
            continue
        payload = build_payload(user, v, level)
        n = m.Notification(user_id=user.id, budget_id=b.id, level=level,
                           title="Budget exceeded" if level == "exceeded" else "Budget threshold reached",
                           message=payload["message"])
        db.add(n)
        created.append(n)
        send_n8n(payload)
    if created:
        db.commit()
    return created
