"""Prints 'mysql' if the MySQL server from .env is reachable with those credentials, else 'sqlite'."""
import sys

from sqlalchemy import create_engine, text

from app.config import get_settings

s = get_settings()
if s.database_url:
    print("sqlite" if s.database_url.startswith("sqlite") else "mysql")
    sys.exit(0)
try:
    eng = create_engine(s.sqlalchemy_url, connect_args={"connect_timeout": 3})
    with eng.connect() as c:
        c.execute(text("SELECT 1"))
    print("mysql")
except Exception:  # noqa: BLE001
    print("sqlite")
