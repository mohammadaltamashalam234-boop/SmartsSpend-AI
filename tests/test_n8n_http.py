"""Verifies the real outbound HTTP call to an n8n-style webhook (local receiver, no mocks of httpx)."""
import json
import threading
from datetime import date
from http.server import BaseHTTPRequestHandler, HTTPServer

from app.config import get_settings


def test_budget_alert_is_posted_to_webhook_with_secret(client, auth, monkeypatch):
    received = {}

    class H(BaseHTTPRequestHandler):
        def do_POST(self):
            received["secret"] = self.headers.get("X-SmartSpend-Secret")
            received["body"] = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            self.send_response(200); self.end_headers(); self.wfile.write(b'{"received":true}')
        def log_message(self, *a): pass

    srv = HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.handle_request, daemon=True).start()
    s = get_settings()
    monkeypatch.setattr(s, "n8n_webhook_url", f"http://127.0.0.1:{srv.server_port}/webhook/smartspend-budget-alert")
    monkeypatch.setattr(s, "n8n_webhook_secret", "shh")

    t = date.today()
    cat = client.get("/api/categories", headers=auth).json()[0]["id"]
    client.post("/api/budgets", headers=auth, json={"year": t.year, "month": t.month, "amount": 100, "category_id": cat})
    client.post("/api/expenses", headers=auth, json={"category_id": cat, "amount": 120, "date": t.isoformat(), "description": "Big"})
    srv.server_close()
    assert received["secret"] == "shh"
    assert received["body"]["level"] == "exceeded" and received["body"]["user"]["email"] == "alice@example.com"
    assert received["body"]["budget"]["percent_used"] == 120.0


def test_webhook_failure_does_not_break_expense_creation(client, auth, monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "n8n_webhook_url", "http://127.0.0.1:9/unreachable")
    t = date.today()
    client.post("/api/budgets", headers=auth, json={"year": t.year, "month": t.month, "amount": 10})
    r = client.post("/api/expenses", headers=auth, json={"amount": 50, "date": t.isoformat(), "description": "x"})
    assert r.status_code == 201
    assert client.get("/api/notifications", headers=auth).json()[0]["level"] == "exceeded"
