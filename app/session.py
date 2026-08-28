"""Process-wide LinkedIn session manager.

Logging in (or presenting a cookie) is expensive and — for programmatic login —
challenge-prone, so we do it **once** and reuse the authenticated client across
requests. Re-authenticating on every call is the single biggest way to get an
account flagged, so this module deliberately holds one client open.

Auth precedence:
  1. explicit session cookies (LI_AT + JSESSIONID)   ← most direct, lowest risk
  2. programmatic login (LINKEDIN_EMAIL + PASSWORD)   ← fully browser-free

A `threading.Lock` guards construction because FastAPI runs sync routes in a
threadpool, so concurrent requests could otherwise each trigger a login.
"""
from __future__ import annotations

import threading
from typing import Optional

from .config import settings
from .errors import ConfigurationError
from .linkedin_client import LinkedInClient

_lock = threading.Lock()
_client: Optional[LinkedInClient] = None


def _build_client() -> LinkedInClient:
    if settings.linkedin_cookie or (settings.li_at and settings.jsessionid):
        return LinkedInClient(
            li_at=settings.li_at or None,
            jsessionid=settings.jsessionid or None,
            cookie_header=settings.linkedin_cookie,
        )
    if settings.linkedin_email and settings.linkedin_password:
        return LinkedInClient.from_credentials(
            settings.linkedin_email, settings.linkedin_password
        )
    raise ConfigurationError(
        "No LinkedIn auth configured. Set LI_AT + JSESSIONID, or "
        "LINKEDIN_EMAIL + LINKEDIN_PASSWORD (see .env.example)."
    )


def get_client() -> LinkedInClient:
    """Return the shared authenticated client, creating it on first use."""
    global _client
    with _lock:
        if _client is None:
            _client = _build_client()
        return _client


def reset_client() -> None:
    """Drop the cached client (e.g. after the session expires) so the next
    get_client() re-authenticates."""
    global _client
    with _lock:
        if _client is not None:
            try:
                _client.close()
            except Exception:
                pass
        _client = None
