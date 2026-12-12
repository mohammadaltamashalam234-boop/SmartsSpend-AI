"""Central configuration. All secrets come from environment variables (.env)."""
from functools import lru_cache
from urllib.parse import quote_plus

from pydantic_settings import BaseSettings, SettingsConfigDict


# Retired Gemini models -> current replacement (Google retired gemini-2.5-flash on 2026-12-01)
RETIRED_GEMINI_MODELS = {
    "gemini-2.5-flash": "gemini-3.5-flash-lite", "gemini-2.5-pro": "gemini-3.5-flash",
    "gemini-2.0-flash": "gemini-3.5-flash-lite", "gemini-2.0-flash-001": "gemini-3.5-flash-lite",
    "gemini-2.0-flash-lite": "gemini-3.5-flash-lite", "gemini-2.0-flash-lite-001": "gemini-3.5-flash-lite",
    "gemini-1.5-flash": "gemini-3.5-flash-lite", "gemini-1.5-pro": "gemini-3.5-flash",
}


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=(".env", "../.env"), extra="ignore")

    app_name: str = "SmartSpend AI"
    environment: str = "development"

    # --- Security ---
    secret_key: str = "dev-only-insecure-key-change-me-please-0123456789"
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 60

    # --- Database (MySQL). DATABASE_URL overrides everything (used by tests -> SQLite) ---
    database_url: str | None = None
    mysql_host: str = "localhost"
    mysql_port: int = 3306
    mysql_user: str = "smartspend"
    mysql_password: str = "smartspend_password"
    mysql_database: str = "smartspend"

    cors_origins: str = "http://localhost:5173,http://localhost:3000"

    # --- AI provider: gemini | openai | mock ---
    llm_provider: str = "mock"
    gemini_api_key: str = ""
    # gemini-2.5-flash was retired on 2026-12-01 (now redirected/404). Verify the current list at
    # https://ai.google.dev/gemini-api/docs/models - or run: python -m scripts.check_gemini
    gemini_model: str = "gemini-3.5-flash-lite"
    # tried in order, only when the main model answers 404 NOT_FOUND (retired / not available to your key)
    gemini_fallback_models: str = "gemini-3.5-flash,gemini-3.6-flash"
    openai_api_key: str = ""
    openai_base_url: str = "https://api.openai.com/v1"
    openai_model: str = "gpt-4o-mini"
    llm_timeout_seconds: float = 30.0

    # --- n8n (outbound webhook for budget alerts) ---
    n8n_webhook_url: str = ""
    n8n_webhook_secret: str = ""

    @property
    def sqlalchemy_url(self) -> str:
        if self.database_url:
            return self.database_url
        pw = quote_plus(self.mysql_password)
        return (
            f"mysql+pymysql://{self.mysql_user}:{pw}@{self.mysql_host}:"
            f"{self.mysql_port}/{self.mysql_database}?charset=utf8mb4"
        )

    @property
    def gemini_key(self) -> str:
        """API key with accidental quotes/spaces/BOM/newlines removed (common when pasted into .env)."""
        return self.gemini_api_key.strip().strip("\"'").replace("\ufeff", "").strip()

    @property
    def gemini_models(self) -> list[str]:
        """Main model + fallbacks. A retired model left in an old .env is replaced automatically."""
        main = RETIRED_GEMINI_MODELS.get(self.gemini_model.strip(), self.gemini_model.strip())
        out = [main] + [m.strip() for m in self.gemini_fallback_models.split(",")]
        return [m for i, m in enumerate(out) if m and m not in out[:i]]

    @property
    def gemini_model_note(self) -> str | None:
        old = self.gemini_model.strip()
        if old in RETIRED_GEMINI_MODELS:
            return f"GEMINI_MODEL={old} is retired; using {RETIRED_GEMINI_MODELS[old]} instead (update your .env)."
        return None

    @property
    def cors_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


def validate_production(s: Settings) -> None:
    """Refuse to start a production deployment with a guessable JWT secret."""
    if s.environment.lower() == "production" and (
            len(s.secret_key) < 32 or s.secret_key.startswith(("dev-only", "replace-with", "change"))):
        raise RuntimeError("ENVIRONMENT=production requires a strong random SECRET_KEY (>= 32 chars). "
                           "Generate one: python -c \"import secrets;print(secrets.token_urlsafe(48))\"")


@lru_cache
def get_settings() -> Settings:
    return Settings()
