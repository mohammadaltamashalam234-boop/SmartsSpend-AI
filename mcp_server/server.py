"""SmartSpend MCP server (Model Context Protocol, stdio transport).

Exposes three READ-ONLY tools to any MCP client (Claude Desktop, OpenClaw, MCP Inspector ...):
    get_expense_summary, get_monthly_budget, get_category_breakdown

Security model: the server is bound to ONE user. At start-up it validates the SmartSpend JWT in the environment
variable SMARTSPEND_MCP_TOKEN (obtain it from POST /api/auth/login). Tools take no user id parameter, so a
client/LLM cannot ask for another person's data. A revoked/expired token stops the server from serving data.

Run:  SMARTSPEND_MCP_TOKEN=<jwt> python -m mcp_server.server
"""
import os
import sys

import jwt
from mcp.server.fastmcp import FastMCP

from app import models as m
from app.database import SessionLocal
from app.security import decode_token
from app.services import tools

mcp = FastMCP("smartspend")


def _authenticate() -> int:
    """Validate the bound token on every call (so logout/expiry takes effect immediately)."""
    token = os.environ.get("SMARTSPEND_MCP_TOKEN", "")
    if not token:
        raise PermissionError("SMARTSPEND_MCP_TOKEN is not set")
    try:
        payload = decode_token(token)
    except jwt.PyJWTError as exc:
        raise PermissionError("Invalid or expired token") from exc
    with SessionLocal() as db:
        if db.query(m.RevokedToken).filter_by(jti=payload["jti"]).first():
            raise PermissionError("Token has been revoked")
        user = db.get(m.User, int(payload["sub"]))
        if not user or not user.is_active:
            raise PermissionError("User not found")
        return user.id


def _call(name: str, year: int | None, month: int | None) -> dict:
    uid = _authenticate()
    with SessionLocal() as db:
        return tools.TOOLS[name](db, uid, year, month)


@mcp.tool()
def get_expense_summary(year: int | None = None, month: int | None = None) -> dict:
    """Income, expenses, balance, savings and savings rate for a month (defaults to the current month)."""
    return _call("get_expense_summary", year, month)


@mcp.tool()
def get_monthly_budget(year: int | None = None, month: int | None = None) -> dict:
    """All budgets of a month with spent amount, remaining amount, percent used and status (ok/warning/exceeded)."""
    return _call("get_monthly_budget", year, month)


@mcp.tool()
def get_category_breakdown(year: int | None = None, month: int | None = None) -> dict:
    """Spending per category for a month, with percentage share, sorted by amount."""
    return _call("get_category_breakdown", year, month)


if __name__ == "__main__":
    if not os.environ.get("SMARTSPEND_MCP_TOKEN"):
        print("Set SMARTSPEND_MCP_TOKEN (JWT from /api/auth/login) first.", file=sys.stderr)
        sys.exit(1)
    mcp.run(transport="stdio")
