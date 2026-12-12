from datetime import date

import httpx
import pytest

TODAY = date.today().isoformat()


@pytest.fixture
def seeded(client, auth):
    cats = {c["name"]: c["id"] for c in client.get("/api/categories", headers=auth).json()}
    client.post("/api/income", headers=auth, json={"source": "Salary", "amount": 50000, "date": TODAY})
    client.post("/api/expenses", headers=auth, json={"category_id": cats["Food & Dining"], "amount": 4000, "date": TODAY, "description": "Swiggy dinner"})
    client.post("/api/expenses", headers=auth, json={"category_id": cats["Transport"], "amount": 1500, "date": TODAY, "description": "Uber rides"})
    client.post("/api/budgets", headers=auth, json={"year": date.today().year, "month": date.today().month, "amount": 5000, "category_id": cats["Food & Dining"]})
    return cats


def test_ai_chat_demo_mode_uses_real_data_and_persists(client, auth, seeded):
    assert client.get("/api/ai/status", headers=auth).json()["mode"] == "demo"
    r = client.post("/api/ai/chat", headers=auth, json={"message": "How much did I spend on food and Swiggy?"})
    assert r.status_code == 200
    reply = r.json()["reply"]
    assert "Food & Dining" in reply["content"] and "4000.00" in reply["content"]
    assert reply["meta"]["mode"] == "demo" and "get_category_breakdown" in reply["meta"]["tools_used"]
    assert any("Swiggy" in t or "tokenised" in t for t in reply["meta"]["retrieval_trace"])
    cid = r.json()["conversation_id"]
    msgs = client.get(f"/api/ai/conversations/{cid}/messages", headers=auth).json()
    assert [m["role"] for m in msgs] == ["user", "assistant"]


def test_ai_conversation_isolated_between_users(client, auth, auth_bob, seeded):
    cid = client.post("/api/ai/chat", headers=auth, json={"message": "hi"}).json()["conversation_id"]
    assert client.get(f"/api/ai/conversations/{cid}/messages", headers=auth_bob).status_code == 404
    assert client.post("/api/ai/chat", headers=auth_bob, json={"message": "x", "conversation_id": cid}).status_code == 404


def test_rag_never_retrieves_other_users_transactions(client, auth, auth_bob, seeded):
    r = client.post("/api/ai/chat", headers=auth_bob, json={"message": "Swiggy Uber spending"})
    assert r.json()["reply"]["meta"]["user_records_used"] == 0
    assert "4000" not in r.json()["reply"]["content"]


def test_rag_retrieves_knowledge_base_chunk():
    from app.services import rag
    kb = rag.load_kb()
    assert len(kb) >= 10
    from app.database import SessionLocal
    with SessionLocal() as db:
        hits = rag.retrieve(db, 1, "how do I build an emergency fund")["kb"]
    assert hits and hits[0]["title"] == "Emergency fund"


def test_ai_provider_error_returns_502_and_does_not_leak_key(client, auth, seeded, monkeypatch):
    from app.config import get_settings
    s = get_settings()
    monkeypatch.setattr(s, "llm_provider", "gemini")
    monkeypatch.setattr(s, "gemini_api_key", "SECRET-KEY-123")

    def boom(*a, **k):
        raise httpx.ConnectError("network down")
    monkeypatch.setattr(httpx, "post", boom)
    r = client.post("/api/ai/chat", headers=auth, json={"message": "analyse my spending"})
    assert r.status_code == 502 and "unavailable" in r.json()["detail"]
    assert "SECRET-KEY-123" not in r.text


def test_gemini_success_path_builds_grounded_prompt(client, auth, seeded, monkeypatch):
    from app.config import get_settings
    s = get_settings()
    monkeypatch.setattr(s, "llm_provider", "gemini")
    monkeypatch.setattr(s, "gemini_api_key", "k")
    captured = {}

    class Resp:
        status_code = 200
        def raise_for_status(self): pass
        def json(self): return {"candidates": [{"content": {"parts": [{"text": "Cut dining out by 20%."}]}}]}

    def fake_post(url, headers=None, json=None, timeout=None):
        captured.update(url=url, headers=headers, body=json)
        return Resp()
    monkeypatch.setattr(httpx, "post", fake_post)
    r = client.post("/api/ai/chat", headers=auth, json={"message": "Give me budgeting suggestions"})
    assert r.status_code == 200 and r.json()["reply"]["content"] == "Cut dining out by 20%."
    assert r.json()["reply"]["meta"]["mode"] == "gemini"
    assert captured["headers"]["x-goog-api-key"] == "k"
    prompt = captured["body"]["contents"][-1]["parts"][0]["text"]
    assert "Food & Dining 4000.00" in prompt and "Swiggy dinner" in prompt   # real user data in context


def test_ai_analyze_and_validation(client, auth, seeded):
    assert "analysis" in client.post("/api/ai/analyze", headers=auth).json()
    assert client.post("/api/ai/chat", headers=auth, json={"message": ""}).status_code == 422


def test_mcp_tools_scoped_to_user(client, auth, auth_bob, seeded):
    from app.database import SessionLocal
    from app.models import User
    from app.services import tools
    with SessionLocal() as db:
        alice = db.query(User).filter_by(email="alice@example.com").one()
        bob = db.query(User).filter_by(email="bob@example.com").one()
        assert tools.get_expense_summary(db, alice.id)["total_expenses"] == 5500
        assert tools.get_expense_summary(db, bob.id)["total_expenses"] == 0
        assert tools.get_category_breakdown(db, alice.id)["categories"][0]["category"] == "Food & Dining"
        assert tools.get_monthly_budget(db, alice.id)["budgets"][0]["status"] == "warning"


def test_openclaw_summary_endpoint(client, auth, seeded):
    r = client.get("/api/integrations/openclaw/summary", headers=auth)
    assert r.status_code == 200 and "SmartSpend" in r.text and "Food & Dining" in r.text
    assert client.get("/api/integrations/openclaw/summary").status_code == 401


def test_profile_currency_and_password(client, auth):
    assert client.put("/api/profile", headers=auth, json={"currency": "usd", "theme": "dark"}).json()["currency"] == "USD"
    assert client.put("/api/profile", headers=auth, json={"currency": "XXX"}).status_code == 422
    assert client.post("/api/profile/change-password", headers=auth, json={"current_password": "bad", "new_password": "NewPass123"}).status_code == 400
    assert client.post("/api/profile/change-password", headers=auth, json={"current_password": "Passw0rd123", "new_password": "NewPass123"}).status_code == 204
    assert client.post("/api/auth/login", json={"email": "alice@example.com", "password": "NewPass123"}).status_code == 200


def test_missing_gemini_key_is_reported_not_faked(client, auth, monkeypatch):
    from app.config import get_settings
    s = get_settings()
    monkeypatch.setattr(s, "llm_provider", "gemini")
    monkeypatch.setattr(s, "gemini_api_key", "")
    st = client.get("/api/ai/status", headers=auth).json()
    assert st["mode"] == "demo" and "GEMINI_API_KEY" in st["warning"]
    r = client.post("/api/ai/chat", headers=auth, json={"message": "hi"}).json()["reply"]
    assert r["meta"]["mode"] == "demo" and "Demo mode" in r["content"]  # clearly labelled, never presented as Gemini
