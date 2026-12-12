from datetime import date, timedelta

T = date.today()
TODAY = T.isoformat()


def _budget(client, auth, amount, cat=None, threshold=80):
    r = client.post("/api/budgets", headers=auth, json={"year": T.year, "month": T.month, "amount": amount,
                                                        "category_id": cat, "alert_threshold": threshold})
    assert r.status_code == 201, r.text
    return r.json()


def _exp(client, auth, amount, cat=None, d=TODAY, desc="x"):
    return client.post("/api/expenses", headers=auth, json={"category_id": cat, "amount": amount, "date": d, "description": desc})


def test_budget_calculation_progress_and_status(client, auth, food_id):
    b = _budget(client, auth, 1000, food_id)
    _exp(client, auth, 500, food_id)
    v = client.get("/api/budgets", headers=auth).json()[0]
    assert (v["spent"], v["remaining"], v["percent_used"], v["status"]) == (500, 500, 50.0, "ok")
    _exp(client, auth, 350, food_id)
    v = client.get("/api/budgets", headers=auth).json()[0]
    assert v["percent_used"] == 85.0 and v["status"] == "warning"
    _exp(client, auth, 200, food_id)
    v = client.get("/api/budgets", headers=auth).json()[0]
    assert v["status"] == "exceeded" and v["remaining"] == -50
    assert b["id"] == v["id"]


def test_overall_budget_counts_all_categories(client, auth, food_id):
    _budget(client, auth, 1000)
    _exp(client, auth, 300, food_id)
    _exp(client, auth, 200, None)
    assert client.get("/api/budgets", headers=auth).json()[0]["spent"] == 500


def test_duplicate_budget_conflict_and_delete(client, auth, food_id):
    b = _budget(client, auth, 100, food_id)
    assert client.post("/api/budgets", headers=auth, json={"year": T.year, "month": T.month, "amount": 5, "category_id": food_id}).status_code == 409
    assert client.delete(f"/api/budgets/{b['id']}", headers=auth).status_code == 204
    assert client.get("/api/budgets", headers=auth).json() == []


def test_alert_notifications_created_once_per_level(client, auth, food_id):
    _budget(client, auth, 100, food_id)
    _exp(client, auth, 85, food_id)          # warning
    _exp(client, auth, 5, food_id)           # still warning -> no duplicate
    _exp(client, auth, 20, food_id)          # exceeded
    notes = client.get("/api/notifications", headers=auth).json()
    assert sorted(n["level"] for n in notes) == ["exceeded", "warning"]
    assert client.post("/api/notifications/read-all", headers=auth).status_code == 204
    assert all(n["is_read"] for n in client.get("/api/notifications", headers=auth).json())


def test_n8n_webhook_called_on_threshold(client, auth, food_id, monkeypatch):
    sent = []
    from app.services import alerts
    monkeypatch.setattr(alerts, "send_n8n", lambda payload: sent.append(payload) or True)
    _budget(client, auth, 100, food_id)
    _exp(client, auth, 90, food_id)
    assert len(sent) == 1 and sent[0]["event"] == "budget_threshold" and sent[0]["level"] == "warning"
    assert sent[0]["budget"]["percent_used"] == 90.0 and sent[0]["user"]["email"] == "alice@example.com"


def test_dashboard_calculations(client, auth, food_id):
    client.post("/api/income", headers=auth, json={"source": "Salary", "amount": 10000, "date": TODAY})
    _exp(client, auth, 2500, food_id, desc="Groceries")
    _exp(client, auth, 500, None, desc="Misc")
    d = client.get("/api/analytics/dashboard", headers=auth).json()
    s = d["summary"]
    assert s["total_income"] == 10000 and s["total_expenses"] == 3000
    assert s["remaining_balance"] == 7000 and s["monthly_savings"] == 7000 and s["savings_rate"] == 70.0
    cats = {c["category"]: c for c in d["category_breakdown"]}
    assert cats["Food & Dining"]["amount"] == 2500 and cats["Uncategorized"]["amount"] == 500
    assert len(d["monthly_trend"]) == 6 and d["monthly_trend"][-1]["expenses"] == 3000
    assert len(d["recent_transactions"]) == 3


def test_weekly_and_monthly_analytics(client, auth):
    _exp(client, auth, 100)
    _exp(client, auth, 50, d=(T - timedelta(days=8)).isoformat())
    w = client.get("/api/analytics/weekly?weeks=4", headers=auth).json()
    assert len(w) == 4 and sum(x["expenses"] for x in w) == 150
    m = client.get("/api/analytics/monthly?months=3", headers=auth).json()
    assert len(m) == 3


def test_csv_export_content_and_formula_injection(client, auth, food_id):
    _exp(client, auth, 10, food_id, desc="=HYPERLINK(\"http://evil\")")
    client.post("/api/income", headers=auth, json={"source": "Salary", "amount": 100, "date": TODAY})
    r = client.get(f"/api/reports/export.csv?start_date={T.replace(day=1)}&end_date={TODAY}", headers=auth)
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/csv")
    lines = r.text.strip().splitlines()
    assert lines[0].startswith("date,type,category,description") and len(lines) == 3
    assert "'=HYPERLINK" in r.text  # neutralised
    assert client.get(f"/api/reports/export.csv?start_date={TODAY}&end_date=2000-01-01", headers=auth).status_code == 422
