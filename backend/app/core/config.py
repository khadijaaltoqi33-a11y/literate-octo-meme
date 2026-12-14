"""Application settings, read from environment variables (and the repo-level .env in development)."""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT_ENV = Path(__file__).resolve().parents[3] / ".env"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=ROOT_ENV, extra="ignore")

    app_env: Literal["development", "test", "production"] = "development"
    app_name: str = "DAFTER AI API"

    db_host: str = "127.0.0.1"
    db_port: int = 5432
    db_name: str = "dafter"
    test_db_name: str = "dafter_test"
    dafter_app_password: SecretStr
    dafter_migrator_password: SecretStr

    jwt_secret: SecretStr
    jwt_issuer: str = "dafter-api"
    jwt_audience: str = "dafter-web"
    access_token_minutes: int = 15
    refresh_token_days: int = 14
    cookie_secure: bool = False
    cors_origins: str = "http://localhost:3000"
    trust_proxy_headers: bool = True

    login_rate_limit: str = "5/minute"
    register_rate_limit: str = "5/minute"
    max_failed_logins: int = 5
    lockout_minutes: int = 15

    demo_account_password: SecretStr | None = None

    # ---- AI (Phase 3). Nothing is enabled by default: with no provider configured the assistant runs in the
    # deterministic "rules" mode and says so. Keys are read from the environment only, never from code.
    llm_provider: Literal["auto", "ollama", "gemini", "openai", "rules"] = "auto"
    llm_provider_order: str = "ollama,gemini,openai"
    llm_timeout_s: float = 15.0
    ollama_base_url: str | None = None
    ollama_model: str = "qwen2.5:7b-instruct"
    openai_api_key: SecretStr | None = None
    openai_base_url: str = "https://api.openai.com/v1"
    openai_model: str = "gpt-4o-mini"
    gemini_api_key: SecretStr | None = None
    gemini_base_url: str = "https://generativelanguage.googleapis.com/v1beta"
    gemini_model: str = "gemini-1.5-flash"
    # speech-to-text: none | openai | openai_compatible (e.g. a local faster-whisper server) | gemini
    stt_provider: Literal["none", "openai", "openai_compatible", "gemini"] = "none"
    stt_base_url: str | None = None
    stt_model: str = "whisper-1"
    stt_api_key: SecretStr | None = None
    # text-to-speech: browser (Web Speech API in the user's browser) | openai
    tts_provider: Literal["browser", "openai"] = "browser"
    tts_model: str = "tts-1"
    tts_voice: str = "alloy"
    ai_chat_rate_limit: str = "30/minute"
    ai_voice_rate_limit: str = "10/minute"
    ai_action_ttl_minutes: int = 15
    # ---- Phase 5. The passport signing key may be set explicitly; otherwise it is derived (HMAC) from JWT_SECRET
    # with a fixed label, so it is never hard-coded and differs per deployment.
    passport_signing_key: SecretStr | None = None
    public_app_url: str = "http://localhost:3000"   # printed in passport PDFs for the verification page
    scheduler_enabled: bool = False   # in-process scheduled analysis jobs (one runner via advisory lock)
    # ---- Phase 6. Guided judge demonstration: one-click sign-in to the FICTIONAL demo accounts (never the
    # administrator) and a confirmed reset of a demo business. Off by default; refused when APP_ENV=production.
    demo_mode: bool = False

    @field_validator("jwt_secret")
    @classmethod
    def _strong_secret(cls, v: SecretStr) -> SecretStr:
        if len(v.get_secret_value()) < 32:
            raise ValueError("JWT_SECRET must be at least 32 characters")
        return v

    @model_validator(mode="after")
    def _no_demo_in_production(self) -> "Settings":
        if self.demo_mode and self.app_env == "production":
            raise ValueError("DEMO_MODE must not be enabled when APP_ENV=production")
        if self.app_env == "production":
            if not self.cookie_secure:
                raise ValueError("COOKIE_SECURE must be true when APP_ENV=production (session cookies over HTTPS only)")
            origins = [o.strip() for o in self.cors_origins.split(",") if o.strip()]
            if not origins or any(o == "*" or not o.startswith("https://") for o in origins):
                raise ValueError("CORS_ORIGINS must list explicit https:// origins when APP_ENV=production")
        return self

    @property
    def active_db_name(self) -> str:
        return self.test_db_name if self.app_env == "test" else self.db_name

    def dsn(self, role: Literal["app", "migrator"] = "app", db: str | None = None) -> str:
        user = "dafter_app" if role == "app" else "dafter_migrator"
        pw = (self.dafter_app_password if role == "app" else self.dafter_migrator_password).get_secret_value()
        from urllib.parse import quote

        return f"postgresql+asyncpg://{user}:{quote(pw, safe='')}@{self.db_host}:{self.db_port}/{db or self.active_db_name}"

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]
