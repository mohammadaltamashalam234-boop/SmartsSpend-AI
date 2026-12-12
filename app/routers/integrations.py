"""n8n + OpenClaw integration endpoints."""
from datetime import date

from fastapi import APIRouter, Depends
from fastapi.responses import PlainTextResponse
from sqlalchemy.orm import Session

from .. import models as m
from ..config import get_settings
from ..database import get_db
from ..deps import get_current_user
from ..services import alerts, llm, tools

router = APIRouter(prefix="/api/integrations", tags=["Integrations (n8n, OpenClaw, MCP)"])


@router.get("/status")
def status_(user: m.User = Depends(get_current_user)):
    s = get_settings()
    return {"llm_mode": llm.active_mode(), "n8n_configured": bool(s.n8n_webhook_url),
            "mcp": "run: python -m mcp_server.server (stdio) with SMARTSPEND_MCP_TOKEN",
            "openclaw": "copy integrations/openclaw/smartspend to ~/.openclaw/workspace/skills/"}


@router.post("/n8n/test")
def n8n_test(user: m.User = Depends(get_current_user)):
    """Sends a sample budget alert to the configured n8n webhook so the workflow can be verified."""
    view = {"id": 0, "year": date.today().year, "month": date.today().month, "category_name": "Food & Dining",
            "amount": 1000.0, "spent": 850.0, "percent_used": 85.0, "alert_threshold": 80}
    payload = alerts.build_payload(user, view, "warning")
    payload["test"] = True
    sent = alerts.send_n8n(payload)
    return {"sent": sent, "configured": bool(get_settings().n8n_webhook_url), "payload": payload}


@router.get("/openclaw/summary", response_class=PlainTextResponse)
def openclaw_summary(user: m.User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Compact plain-text summary designed for chat channels (WhatsApp/Telegram) driven by OpenClaw."""
    s = tools.get_expense_summary(db, user.id)
    b = tools.get_monthly_budget(db, user.id)["budgets"]
    c = tools.get_category_breakdown(db, user.id)["categories"][:3]
    cur = user.currency
    lines = [f"SmartSpend - {s['year']}-{s['month']:02d}",
             f"Income: {cur} {s['total_income']:.2f} | Spent: {cur} {s['total_expenses']:.2f} | "
             f"Left: {cur} {s['remaining_balance']:.2f} | Savings rate: {s['savings_rate']}%"]
    if c:
        lines.append("Top categories: " + ", ".join(f"{x['category']} {x['amount']:.0f}" for x in c))
    for x in b:
        lines.append(f"Budget {x['category_name'] or 'Overall'}: {x['percent_used']}% used ({x['status']})")
    return "\n".join(lines)
