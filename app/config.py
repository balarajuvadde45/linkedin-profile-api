"""Application configuration, loaded from environment variables / a local .env file.

Secrets (LI_AT, JSESSIONID, ...) are NEVER hard-coded. Locally they come from a
git-ignored `.env`; in production they come from the platform's secret store
(e.g. Render environment variables).
"""
from __future__ import annotations

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # ── LinkedIn authentication ───────────────────────────────────────────────
    # Two supported modes (see README). Cookie mode takes precedence when set.
    #
    # Mode A — session cookies captured once from a logged-in session:
    linkedin_cookie: str = ""
    li_at: str = ""
    jsessionid: str = ""
    # Mode B — programmatic login (purely reverse-engineered, NO browser): the
    # app POSTs these to LinkedIn's internal auth endpoint to obtain a session.
    linkedin_email: str = ""
    linkedin_password: str = ""

    # Optional: require callers to present this via the X-API-Key header.
    api_key: str = ""

    # Optional: outbound proxy for LinkedIn requests.
    proxy_url: str = ""

    # In-memory cache TTL, in seconds.
    cache_ttl: int = 3600

    @property
    def is_configured(self) -> bool:
        """True when at least one LinkedIn auth mode is fully configured."""
        cookie_mode = bool(self.linkedin_cookie or (self.li_at and self.jsessionid))
        credential_mode = bool(self.linkedin_email and self.linkedin_password)
        return cookie_mode or credential_mode


settings = Settings()
