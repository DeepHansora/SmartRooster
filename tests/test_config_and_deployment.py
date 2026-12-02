"""Tests for deployment configuration, DATABASE_URL normalization, and Alembic escaping."""

from __future__ import annotations

from alembic.config import Config

from app.core.config import Settings


def test_database_url_normalization() -> None:
    """Render postgres:// and postgresql:// URLs normalize to postgresql+psycopg://."""
    s1 = Settings(database_url="postgres://user:pass@host.render.com:5432/db")
    assert s1.database_url == "postgresql+psycopg://user:pass@host.render.com:5432/db"

    s2 = Settings(database_url="postgresql://user:pass@host.render.com:5432/db")
    assert s2.database_url == "postgresql+psycopg://user:pass@host.render.com:5432/db"

    s3 = Settings(database_url="postgresql+psycopg://user:pass@localhost:5432/smartroster")
    assert s3.database_url == "postgresql+psycopg://user:pass@localhost:5432/smartroster"

    # Existing explicit drivers are preserved
    s4 = Settings(database_url="postgresql+asyncpg://user:pass@localhost:5432/smartroster")
    assert s4.database_url == "postgresql+asyncpg://user:pass@localhost:5432/smartroster"


def test_alembic_config_percentage_escaping_round_trip() -> None:
    """Escaping % as %% in ConfigParser preserves % in the resolved sqlalchemy.url."""
    raw_url = "postgresql+psycopg://user:p%40ss%word@host.render.com:5432/db"
    cfg = Config("alembic.ini")
    cfg.set_main_option("sqlalchemy.url", raw_url.replace("%", "%%"))
    assert cfg.get_main_option("sqlalchemy.url") == raw_url
