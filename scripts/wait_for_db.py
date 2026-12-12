import sys
import time

from sqlalchemy import text

from app.database import engine

for i in range(60):
    try:
        with engine.connect() as c:
            c.execute(text("SELECT 1"))
        print("Database is ready")
        sys.exit(0)
    except Exception as exc:  # noqa: BLE001
        print(f"Waiting for database ({i + 1}/60): {exc.__class__.__name__}")
        time.sleep(2)
print("Database not reachable"); sys.exit(1)
