"""Provider-agnostic LLM client. Real providers: Gemini (REST) and any OpenAI-compatible API.
'mock' is the offline demo mode and is never used silently when a real provider is configured and healthy.

Gemini notes (verified against Google's docs, Dec 2026):
  * gemini-2.5-flash was retired on 2026-12-01 -> default is now gemini-3.5-flash-lite (+ fallbacks).
  * Gemini 3.x: do NOT send temperature/top_p/top_k (not recommended; newer models answer HTTP 400).
  * AI Studio keys now start with "AQ." (older: "AIza"); both work with the x-goog-api-key header.
  * maxOutputTokens is a combined limit for thinking + visible text, so keep it generous.
"""
import re

import httpx

from ..config import get_settings

API_ROOT = "https://generativelanguage.googleapis.com/v1beta"
_KEY_PATTERNS = re.compile(r"(AIza[0-9A-Za-z_\-]{20,}|AQ\.[0-9A-Za-z_\-\.]{20,})")


class LLMError(Exception):
    """Raised when the configured provider cannot produce an answer. Message is safe to show to users."""

    def __init__(self, message: str, http_status: int | None = None, hint: str | None = None):
        super().__init__(message)
        self.http_status, self.hint = http_status, hint


def redact(text: str, *secrets: str) -> str:
    for sec in secrets:
        if sec:
            text = text.replace(sec, "***")
    return _KEY_PATTERNS.sub("***", text)


def active_mode() -> str:
    """Returns 'gemini' | 'openai' | 'demo'. A real provider without a key degrades to demo mode."""
    s = get_settings()
    p = s.llm_provider.lower()
    if p == "gemini" and s.gemini_key:
        return "gemini"
    if p == "openai" and s.openai_api_key:
        return "openai"
    return "demo"


def config_warning() -> str | None:
    """Explains why demo mode is active although a real provider was requested (never silent)."""
    s = get_settings()
    p = s.llm_provider.lower()
    if p == "gemini" and not s.gemini_key:
        return "LLM_PROVIDER=gemini but GEMINI_API_KEY is empty - running in demo mode. Add the key to .env and restart the backend."
    if p == "openai" and not s.openai_api_key:
        return "LLM_PROVIDER=openai but OPENAI_API_KEY is empty - running in demo mode. Add the key to .env and restart the backend."
    if p not in ("gemini", "openai", "mock"):
        return f"Unknown LLM_PROVIDER '{s.llm_provider}' - running in demo mode (use gemini, openai or mock)."
    return None


# ---------------- Gemini helpers ----------------
def _google_error(resp: httpx.Response) -> tuple[str, str]:
    """(status, message) from Google's error JSON, e.g. ('INVALID_ARGUMENT', 'API key not valid ...')."""
    try:
        e = resp.json()["error"]
        return str(e.get("status", "")), str(e.get("message", ""))
    except Exception:  # noqa: BLE001
        return "", (resp.text or "")[:300]


def gemini_hint(http: int, status: str, message: str, model: str) -> str:
    m = message.lower()
    if "api key" in m or status in ("UNAUTHENTICATED",) or "access_token_type" in m:
        return ("The API key was rejected. Create a fresh key at https://aistudio.google.com/app/apikey, paste it as "
                "GEMINI_API_KEY in .env without quotes/spaces, and restart. (Keys starting with 'AQ.' are valid.)")
    if status == "PERMISSION_DENIED" or http == 403:
        return "Key lacks permission: enable the Generative Language API for its project or use an unrestricted AI Studio key."
    if http == 404 or status == "NOT_FOUND":
        return f"Model '{model}' is retired or unavailable to this key. Run `python -m scripts.check_gemini` to list usable models, then set GEMINI_MODEL."
    if http == 429 or status == "RESOURCE_EXHAUSTED":
        return "Rate limit / free-tier quota reached. Wait a minute or enable billing."
    if "location" in m or status == "FAILED_PRECONDITION":
        return "Gemini API is not available for this key's region/billing setup (FAILED_PRECONDITION). Check AI Studio billing & region."
    if http == 400:
        return ("Request rejected by the model (INVALID_ARGUMENT). Gemini 3.x rejects legacy parameters such as temperature/"
                "thinking_budget; this app no longer sends them. Run `python -m scripts.check_gemini` for details.")
    return "Check network access to generativelanguage.googleapis.com and run `python -m scripts.check_gemini`."


def _gemini_generate(system: str, history: list[dict], user_prompt: str) -> str:
    s = get_settings()
    key = s.gemini_key
    contents = [{"role": "user" if h["role"] == "user" else "model", "parts": [{"text": h["content"]}]} for h in history]
    contents.append({"role": "user", "parts": [{"text": user_prompt}]})
    body = {"system_instruction": {"parts": [{"text": system}]}, "contents": contents,
            # NOTE: no temperature/top_p/top_k and no thinking_budget (rejected / not recommended on Gemini 3.x)
            "generationConfig": {"maxOutputTokens": 4096}}
    last_error: LLMError | None = None
    for model in s.gemini_models:
        try:
            r = httpx.post(f"{API_ROOT}/models/{model}:generateContent",
                           headers={"x-goog-api-key": key, "Content-Type": "application/json"},
                           json=body, timeout=s.llm_timeout_seconds)
        except httpx.HTTPError as exc:
            raise LLMError("Cannot reach Google's Gemini API (network/proxy/firewall problem)",
                           hint="Check internet access to generativelanguage.googleapis.com.") from exc
        if r.status_code >= 400:
            status, message = _google_error(r)
            err = LLMError(f"Gemini returned HTTP {r.status_code} ({status or 'error'}) for model '{model}': "
                           f"{redact(message, key)[:300]}", r.status_code, gemini_hint(r.status_code, status, message, model))
            if r.status_code == 404:        # retired/unavailable model -> try the next one
                last_error = err
                continue
            raise err
        data = r.json()
        cands = data.get("candidates") or []
        if not cands:
            block = (data.get("promptFeedback") or {}).get("blockReason")
            raise LLMError(f"Gemini returned no answer{f' (blocked: {block})' if block else ''}")
        parts = (cands[0].get("content") or {}).get("parts") or []
        text = "".join(p.get("text", "") for p in parts if not p.get("thought")).strip()
        if not text:
            raise LLMError(f"Gemini returned an empty answer (finishReason={cands[0].get('finishReason')})")
        return text
    raise last_error or LLMError("No Gemini model available")


def generate(system: str, history: list[dict], user_prompt: str) -> str:
    """history: [{'role': 'user'|'assistant', 'content': str}]. Returns the model text."""
    s = get_settings()
    mode = active_mode()
    try:
        if mode == "gemini":
            return _gemini_generate(system, history, user_prompt)
        if mode == "openai":
            msgs = [{"role": "system", "content": system}, *history, {"role": "user", "content": user_prompt}]
            r = httpx.post(f"{s.openai_base_url.rstrip('/')}/chat/completions",
                           headers={"Authorization": f"Bearer {s.openai_api_key}"},
                           json={"model": s.openai_model, "messages": msgs, "temperature": 0.4},
                           timeout=s.llm_timeout_seconds)
            r.raise_for_status()
            text = r.json()["choices"][0]["message"]["content"].strip()
            if not text:
                raise LLMError("AI provider returned an empty answer")
            return text
        raise LLMError("demo mode: no real provider configured")
    except LLMError:
        raise
    except httpx.HTTPStatusError as exc:
        raise LLMError(f"AI provider returned HTTP {exc.response.status_code}", exc.response.status_code) from exc
    except (httpx.HTTPError, KeyError, IndexError, ValueError) as exc:
        raise LLMError("AI provider is unreachable or returned an unexpected response") from exc


def diagnose() -> dict:
    """Step-by-step Gemini connectivity check used by `python -m scripts.check_gemini` and /api/ai/diagnose.
    Never returns or logs the key."""
    s = get_settings()
    key = s.gemini_key
    steps: list[dict] = []

    def add(name, ok, detail):
        steps.append({"step": name, "ok": ok, "detail": redact(str(detail), key)})
        return ok

    add("Provider selected", s.llm_provider.lower() == "gemini", f"LLM_PROVIDER={s.llm_provider}")
    if s.gemini_model_note:
        add("Model setting", False, s.gemini_model_note)
    if not key:
        add("API key present", False, "GEMINI_API_KEY is empty")
        return {"ok": False, "steps": steps, "hint": "Add GEMINI_API_KEY to .env and restart."}
    fmt_ok = key.startswith(("AIza", "AQ."))
    add("API key format", fmt_ok, f"{len(key)} characters, starts with '{key[:3]}...' (valid prefixes: AIza / AQ.)")
    available: list[str] = []
    try:
        r = httpx.get(f"{API_ROOT}/models", params={"pageSize": 200}, headers={"x-goog-api-key": key}, timeout=15)
        if r.status_code == 200:
            for m in r.json().get("models", []):
                if "generateContent" in m.get("supportedGenerationMethods", []):
                    available.append(m["name"].removeprefix("models/"))
            add("List models (key accepted)", True, f"{len(available)} models support generateContent")
        else:
            st, msg = _google_error(r)
            add("List models (key accepted)", False, f"HTTP {r.status_code} {st}: {msg[:200]}")
            return {"ok": False, "steps": steps, "hint": gemini_hint(r.status_code, st, msg, s.gemini_model)}
    except httpx.HTTPError as exc:
        add("Reach generativelanguage.googleapis.com", False, exc.__class__.__name__)
        return {"ok": False, "steps": steps, "hint": "Network cannot reach Google (firewall/proxy/offline)."}
    chosen = next((m for m in s.gemini_models if m in available), None)
    add("Configured model available", chosen is not None,
        f"tried {s.gemini_models}; " + (f"using '{chosen}'" if chosen else "none available"))
    if not chosen:
        flash = [m for m in available if "flash" in m and "preview" not in m][:8]
        return {"ok": False, "steps": steps, "available_models": flash,
                "hint": f"Set GEMINI_MODEL to one of: {', '.join(flash) or 'see ListModels'}"}
    try:
        text = _gemini_generate("Reply with the single word OK.", [], "ping")
        add("Test generation", True, f"model replied: {text[:40]!r}")
        return {"ok": True, "steps": steps, "model": chosen}
    except LLMError as exc:
        add("Test generation", False, f"{exc}")
        return {"ok": False, "steps": steps, "hint": exc.hint}
