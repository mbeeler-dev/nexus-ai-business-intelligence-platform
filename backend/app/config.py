"""Typed settings. Everything secret comes from the environment; nothing has an insecure default."""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr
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
    # Only read by the seed command, to create the first owner account.
    admin_email: str = "owner@apex.example"
    admin_password: SecretStr | None = None


@lru_cache
def get_settings() -> Settings:
    return Settings()
