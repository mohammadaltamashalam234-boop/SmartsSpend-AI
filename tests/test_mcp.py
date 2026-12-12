"""Starts the real MCP server as a subprocess (stdio) and calls its tools through the official MCP client."""
import asyncio
import json
import os
import sys
from datetime import date
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

BACKEND = Path(__file__).resolve().parents[1]


def _seed(db_url: str) -> str:
    from app import models as m
    from app.database import Base
    from app.security import create_access_token, hash_password
    eng = create_engine(db_url)
    Base.metadata.create_all(eng)
    with sessionmaker(bind=eng)() as db:
        u = m.User(email="mcp@example.com", full_name="Mcp", password_hash=hash_password("Passw0rd123"))
        other = m.User(email="other@example.com", full_name="Other", password_hash="x")
        db.add_all([u, other]); db.flush()
        c = m.Category(user_id=u.id, name="Food", kind="expense")
        db.add(c); db.flush()
        t = date.today()
        db.add_all([m.Income(user_id=u.id, source="Salary", amount=1000, date=t),
                    m.Expense(user_id=u.id, category_id=c.id, amount=300, date=t, description="Groceries"),
                    m.Expense(user_id=other.id, amount=9999, date=t, description="Other user's secret")])
        db.commit()
        return create_access_token(u.id)[0]


async def _run(token: str, db_url: str):
    env = {**os.environ, "DATABASE_URL": db_url, "SMARTSPEND_MCP_TOKEN": token}
    params = StdioServerParameters(command=sys.executable, args=["-m", "mcp_server.server"], env=env, cwd=str(BACKEND))
    async with stdio_client(params) as (r, w):
        async with ClientSession(r, w) as s:
            await s.initialize()
            names = sorted(t.name for t in (await s.list_tools()).tools)
            summary = await s.call_tool("get_expense_summary", {})
            cats = await s.call_tool("get_category_breakdown", {})
            return names, summary, cats


def test_mcp_server_lists_and_runs_tools_for_bound_user_only(tmp_path):
    db_url = f"sqlite:///{tmp_path/'mcp.db'}"
    token = _seed(db_url)
    names, summary, cats = asyncio.run(_run(token, db_url))
    assert names == ["get_category_breakdown", "get_expense_summary", "get_monthly_budget"]
    s = json.loads(summary.content[0].text)
    assert s["total_income"] == 1000 and s["total_expenses"] == 300  # other user's 9999 not visible
    assert "Other user" not in cats.content[0].text


def test_mcp_server_rejects_invalid_token(tmp_path):
    db_url = f"sqlite:///{tmp_path/'mcp2.db'}"
    _seed(db_url)
    async def go():
        env = {**os.environ, "DATABASE_URL": db_url, "SMARTSPEND_MCP_TOKEN": "not-a-jwt"}
        params = StdioServerParameters(command=sys.executable, args=["-m", "mcp_server.server"], env=env, cwd=str(BACKEND))
        async with stdio_client(params) as (r, w):
            async with ClientSession(r, w) as s:
                await s.initialize()
                return await s.call_tool("get_expense_summary", {})
    res = asyncio.run(go())
    assert res.isError and "Invalid or expired token" in res.content[0].text
