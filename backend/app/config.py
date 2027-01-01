"""Typed settings. Everything secret comes from the environment; nothing has an insecure default."""

from functools import lru_cache
from pathlib import Path
from typing import Literal, Self

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=Path(__file__).resolve().parents[2] / ".env",
        env_prefix="NEXUS_",
        extra="ignore",
    )

    env: Literal["development", "test", "production"] = "development"
    database_url: str = "postgresql+psycopg://localhost:5432/nexus"
    jwt_secret: SecretStr = Field(min_length=32)
    session_hours: int = 8
    demo_mode: bool = False
    log_level: str = "INFO"
    # "none" keeps the assistant on its deterministic mode.
    ai_provider: Literal["none", "anthropic", "openai", "ollama"] = "none"
    ai_model: str | None = None
    # Without a key, the Anthropic SDK finds its own credentials (ANTHROPIC_API_KEY, `ant` login).
    ai_api_key: SecretStr | None = None
    ai_base_url: str | None = None
    # Websites the Research agent's pages may come from. Exact host names, over HTTPS only.
    research_hosts: list[str] = [
        "en.wikipedia.org",
        "www.census.gov",
        "www.nhtsa.gov",
        "www.federalreserve.gov",
    ]
    # Encrypts saved service keys. Without it, no service or webhook can be connected.
    encryption_key: SecretStr | None = Field(default=None, min_length=32)
    # Shares rate limits between several API processes. Without it, each process counts alone.
    redis_url: str | None = None
    # The Google sign-in app that Gmail, Sheets and Analytics use.
    google_client_id: str | None = None
    google_client_secret: SecretStr | None = None
    # Where people open NEXUS. Google sends them back here.
    public_url: str = "http://localhost:3000"
    # Where outgoing webhooks may be sent. Exact host names, over HTTPS only.
    webhook_hosts: list[str] = []
    model_dir: Path = Path(__file__).resolve().parents[1] / ".models"

    @model_validator(mode="after")
    def check_ai(self) -> Self:
        if self.ai_provider in ("openai", "ollama") and not self.ai_model:
            raise ValueError(f"Set NEXUS_AI_MODEL to the {self.ai_provider} model to use.")
        if self.ai_provider == "openai" and not self.ai_api_key:
            raise ValueError("Set NEXUS_AI_API_KEY to use the openai provider.")
        return self

    # Only read by the seed command, to create the first owner account.
    admin_email: str = "owner@apex.example"
    admin_password: SecretStr | None = None


@lru_cache
def get_settings() -> Settings:
    return Settings()
