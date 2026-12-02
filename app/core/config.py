"""Application settings loaded from environment variables."""

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Typed application configuration."""

    app_name: str = Field(default="SmartRoster", alias="APP_NAME")
    app_env: str = Field(default="development", alias="APP_ENV")
    database_url: str = Field(
        default="postgresql+psycopg://localhost:5432/smartroster",
        alias="DATABASE_URL",
    )

    @field_validator("database_url", mode="before")
    @classmethod
    def normalize_database_url(cls, value: str) -> str:
        """Normalize Render postgres:// and postgresql:// URLs to use psycopg 3."""
        if not isinstance(value, str):
            return value
        trimmed = value.strip()
        if trimmed.startswith("postgres://"):
            return "postgresql+psycopg://" + trimmed[len("postgres://") :]
        if trimmed.startswith("postgresql://"):
            return "postgresql+psycopg://" + trimmed[len("postgresql://") :]
        return trimmed

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        populate_by_name=True,
    )


settings = Settings()
