"""Gemini integration behaviour against a faked Google endpoint (no network, no real key)."""
import httpx
import pytest

from app.config import get_settings
from app.services import llm

KEY = "AQ.Ab8RN6FAKEKEYFORTESTSONLY_0123456789abcdef"


class R:
    def __init__(self, status=200, body=None):
        self.status_code, self._b = status, body if body is not None else {}
        self.text = str(self._b)
    def json(self): return self._b
    def raise_for_status(self):
        if self.status_code >= 400:
            raise httpx.HTTPStatusError("x", request=None, response=self)


def ok(text="Hello"):
    return R(200, {"candidates": [{"content": {"parts": [{"text": text}]}, "finishReason": "STOP"}]})


@pytest.fixture
def gem(monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "llm_provider", "gemini")
    monkeypatch.setattr(s, "gemini_api_key", f'  "{KEY}"  ')          # pasted with quotes + spaces
    monkeypatch.setattr(s, "gemini_model", "gemini-3.5-flash-lite")
    monkeypatch.setattr(s, "gemini_fallback_models", "gemini-3.5-flash,gemini-3.6-flash")
    return s


def test_key_is_cleaned_and_request_is_gemini3_compatible(gem, monkeypatch):
    seen = {}
    def post(url, headers=None, json=None, timeout=None):
        seen.update(url=url, headers=headers, body=json); return ok("Fine")
    monkeypatch.setattr(httpx, "post", post)
    assert llm.generate("sys", [{"role": "user", "content": "a"}, {"role": "assistant", "content": "b"}], "q") == "Fine"
    assert seen["headers"]["x-goog-api-key"] == KEY                     # quotes/spaces stripped
    assert "gemini-3.5-flash-lite:generateContent" in seen["url"]       # retired 2.5 model no longer default
    cfg = seen["body"]["generationConfig"]
    assert "temperature" not in cfg and "topP" not in cfg and "thinkingConfig" not in cfg   # Gemini 3.x safe
    assert [c["role"] for c in seen["body"]["contents"]] == ["user", "model", "user"]


def test_http_400_shows_googles_reason_and_redacts_key(gem, monkeypatch):
    err = {"error": {"code": 400, "status": "INVALID_ARGUMENT", "message": f"temperature is not supported. key={KEY}"}}
    monkeypatch.setattr(httpx, "post", lambda *a, **k: R(400, err))
    with pytest.raises(llm.LLMError) as e:
        llm.generate("s", [], "q")
    assert "HTTP 400" in str(e.value) and "INVALID_ARGUMENT" in str(e.value) and "temperature is not supported" in str(e.value)
    assert KEY not in str(e.value) and e.value.hint and "check_gemini" in e.value.hint


def test_invalid_key_hint(gem, monkeypatch):
    monkeypatch.setattr(httpx, "post", lambda *a, **k: R(401, {"error": {"status": "UNAUTHENTICATED", "message": "API key not valid. Please pass a valid API key."}}))
    with pytest.raises(llm.LLMError) as e:
        llm.generate("s", [], "q")
    assert "aistudio.google.com" in e.value.hint


def test_retired_model_404_falls_back_to_next_model(gem, monkeypatch):
    tried = []
    def post(url, **k):
        tried.append(url.split("/models/")[1].split(":")[0])
        return R(404, {"error": {"status": "NOT_FOUND", "message": "model is no longer available to new users"}}) if len(tried) == 1 else ok("From fallback")
    monkeypatch.setattr(httpx, "post", post)
    assert llm.generate("s", [], "q") == "From fallback"
    assert tried == ["gemini-3.5-flash-lite", "gemini-3.5-flash"]


def test_all_models_404_reports_model_hint(gem, monkeypatch):
    monkeypatch.setattr(httpx, "post", lambda *a, **k: R(404, {"error": {"status": "NOT_FOUND", "message": "gone"}}))
    with pytest.raises(llm.LLMError) as e:
        llm.generate("s", [], "q")
    assert "GEMINI_MODEL" in e.value.hint


def test_thought_parts_are_not_shown_and_empty_answer_is_error(gem, monkeypatch):
    monkeypatch.setattr(httpx, "post", lambda *a, **k: R(200, {"candidates": [{"content": {"parts": [
        {"text": "internal reasoning", "thought": True}, {"text": "Visible answer"}]}}]}))
    assert llm.generate("s", [], "q") == "Visible answer"
    monkeypatch.setattr(httpx, "post", lambda *a, **k: R(200, {"candidates": [{"content": {"parts": []}, "finishReason": "MAX_TOKENS"}]}))
    with pytest.raises(llm.LLMError, match="MAX_TOKENS"):
        llm.generate("s", [], "q")


def test_api_returns_502_with_actionable_message_to_ui(client, auth, gem, monkeypatch):
    monkeypatch.setattr(httpx, "post", lambda *a, **k: R(400, {"error": {"status": "INVALID_ARGUMENT", "message": "bad thing"}}))
    r = client.post("/api/ai/chat", headers=auth, json={"message": "analyze"})
    assert r.status_code == 502 and "bad thing" in r.json()["detail"] and "->" in r.json()["detail"]
    assert KEY not in r.text


def test_diagnose_success_and_failure(client, auth, gem, monkeypatch):
    models = {"models": [{"name": "models/gemini-3.5-flash-lite", "supportedGenerationMethods": ["generateContent"]},
                         {"name": "models/embed", "supportedGenerationMethods": ["embedContent"]}]}
    monkeypatch.setattr(httpx, "get", lambda *a, **k: R(200, models))
    monkeypatch.setattr(httpx, "post", lambda *a, **k: ok("OK"))
    d = client.post("/api/ai/diagnose", headers=auth).json()
    assert d["ok"] is True and d["model"] == "gemini-3.5-flash-lite" and KEY not in str(d)
    monkeypatch.setattr(httpx, "get", lambda *a, **k: R(400, {"error": {"status": "INVALID_ARGUMENT", "message": "API key not valid. Please pass a valid API key."}}))
    d = client.post("/api/ai/diagnose", headers=auth).json()
    assert d["ok"] is False and "aistudio" in d["hint"] and KEY not in str(d)
    monkeypatch.setattr(httpx, "get", lambda *a, **k: R(200, {"models": [{"name": "models/gemini-9-flash", "supportedGenerationMethods": ["generateContent"]}]}))
    d = client.post("/api/ai/diagnose", headers=auth).json()
    assert d["ok"] is False and "gemini-9-flash" in d["hint"]
