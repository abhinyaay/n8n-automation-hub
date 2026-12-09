from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    anthropic_api_key: str = ""
    anthropic_model: str = "claude-sonnet-5-5"

    smtp_host: str = "mailpit"
    smtp_port: int = 1025

    # Money above this needs a person, whatever the model says. A threshold in
    # code is auditable; a threshold in a prompt is a suggestion.
    auto_refund_ceiling: float = 500.0
    auto_invoice_ceiling: float = 25000.0

    @property
    def llm_enabled(self) -> bool:
        return bool(self.anthropic_api_key.strip())


@lru_cache
def get_settings() -> Settings:
    return Settings()
