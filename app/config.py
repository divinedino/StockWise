"""Application settings, read from environment variables with safe defaults."""

import os


class Settings:
    """Central configuration. Production overrides come from environment variables."""

    def __init__(self) -> None:
        self.database_url: str = os.getenv(
            "STOCKWISE_DATABASE_URL", "sqlite:///./stockwise.db"
        )
        # Signs browser sessions. Must be overridden in production.
        self.secret_key: str = os.getenv("STOCKWISE_SECRET_KEY", "dev-only-change-me")
        self.session_cookie_name: str = "stockwise_session"
        self.app_name: str = "StockWise"


settings = Settings()
