import pytest

from app.config import Settings, validate_production


def test_production_rejects_weak_secret():
    for bad in ("short", "dev-only-insecure-key-change-me-please-0123456789", "replace-with-a-long-random-string-at-least-32-chars"):
        with pytest.raises(RuntimeError):
            validate_production(Settings(environment="production", secret_key=bad))
    validate_production(Settings(environment="production", secret_key="x" * 20 + "Q9" * 10))   # strong -> ok
    validate_production(Settings(environment="development", secret_key="short"))                # dev unaffected


def test_retired_gemini_model_in_old_env_is_replaced():
    s = Settings(gemini_model="gemini-2.5-flash", gemini_fallback_models="gemini-3.5-flash")
    assert s.gemini_models[0] == "gemini-3.5-flash-lite" and "retired" in s.gemini_model_note
    assert Settings(gemini_model="gemini-2.5-flash-lite").gemini_models[0] == "gemini-2.5-flash-lite"   # not retired
    assert Settings(gemini_model="gemini-3.5-flash").gemini_model_note is None
