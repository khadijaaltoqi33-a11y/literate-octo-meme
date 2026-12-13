"""Application settings, read from environment variables (and the repo-level .env in development)."""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import SecretStr, field_validator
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

    @field_validator("jwt_secret")
    @classmethod
    def _strong_secret(cls, v: SecretStr) -> SecretStr:
        if len(v.get_secret_value()) < 32:
            raise ValueError("JWT_SECRET must be at least 32 characters")
        return v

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
