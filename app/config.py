"""Application settings, read from environment variables with safe defaults."""

import os


def _normalize_database_url(url: str) -> str:
    """Ensure Postgres URLs from cloud hosts use the installed psycopg (v3) driver."""
    if url.startswith("postgres://"):
        return "postgresql+psycopg://" + url[len("postgres://"):]
    if url.startswith("postgresql://"):
        return "postgresql+psycopg://" + url[len("postgresql://"):]
    return url


class Settings:
    """Central configuration. Production overrides come from environment variables."""

    def __init__(self) -> None:
        self.database_url: str = _normalize_database_url(
            os.getenv("STOCKWISE_DATABASE_URL", "sqlite:///./stockwise.db")
        )
        # Signs browser sessions. Must be overridden in production.
        self.secret_key: str = os.getenv("STOCKWISE_SECRET_KEY", "dev-only-change-me")
        self.session_cookie_name: str = "stockwise_session"
        self.app_name: str = "StockWise"


settings = Settings()
