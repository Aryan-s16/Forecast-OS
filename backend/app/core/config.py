import json
from functools import lru_cache
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_prefix="FORECASTOS_", extra="ignore")

    environment: Literal["development", "test", "production"] = "development"
    database_url: str = "sqlite:///./forecastos.db"
    redis_url: str = "redis://localhost:6379/0"
    api_key: str = "forecastos-dev-key"
    task_mode: Literal["inline", "celery"] = "inline"
    cors_origins: str = "http://localhost:3000"
    max_upload_bytes: int = 10_000_000
    rate_limit_requests: int = 120
    rate_limit_window_seconds: int = 60
    raw_upload_dir: str = "./data/uploads"
    reporting_currency: str = "USD"
    exchange_rates_json: str = '{"USD": 1.0}'
    intelligence_provider: Literal["deterministic", "openai", "gemini"] = "deterministic"
    openai_api_key: str = ""
    openai_model: str = "gpt-5"
    gemini_api_key: str = ""
    gemini_model: str = "gemini-3.5-flash"
    intelligence_timeout_seconds: int = 45
    audit_retention_days: int = 365
    backup_retention_days: int = 30
    notification_provider: Literal["disabled", "smtp"] = "disabled"
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_username: str = ""
    smtp_password: str = ""

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def exchange_rates(self) -> dict[str, float]:
        """Configured reporting-currency rates, expressed in reporting currency units.

        Rates are configuration rather than a live FX feed so an import remains
        reproducible. Invalid values are ignored and the reporting currency is
        always available at a 1.0 rate.
        """
        try:
            raw_rates = json.loads(self.exchange_rates_json)
        except json.JSONDecodeError:
            raw_rates = {}
        rates: dict[str, float] = {self.reporting_currency.upper(): 1.0}
        if isinstance(raw_rates, dict):
            for currency, rate in raw_rates.items():
                try:
                    numeric_rate = float(rate)
                except (TypeError, ValueError):
                    continue
                if len(str(currency).strip()) == 3 and numeric_rate > 0:
                    rates[str(currency).strip().upper()] = numeric_rate
        return rates

    def validate_production_security(self) -> None:
        if self.environment != "production":
            return
        if self.api_key == "forecastos-dev-key" or len(self.api_key) < 32:
            raise RuntimeError("FORECASTOS_API_KEY must be a unique secret of at least 32 characters in production.")
        if not self.cors_origin_list or any(not origin.startswith("https://") for origin in self.cors_origin_list):
            raise RuntimeError("FORECASTOS_CORS_ORIGINS must contain explicit HTTPS origins in production.")
        if self.notification_provider == "smtp" and (not self.smtp_host or not self.smtp_username or not self.smtp_password):
            raise RuntimeError("SMTP notification delivery requires host, username, and password configuration.")


@lru_cache
def get_settings() -> Settings:
    return Settings()
