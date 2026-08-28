"""Typed exceptions for the LinkedIn client.

Each carries an HTTP `status_code` so the API layer can translate it into a
clean response without leaking internals.
"""
from __future__ import annotations


class LinkedInError(Exception):
    """Base class for all LinkedIn client errors."""

    status_code: int = 502

    def __init__(self, message: str):
        super().__init__(message)
        self.message = message


class ConfigurationError(LinkedInError):
    """The server is missing required configuration (e.g. session cookies)."""

    status_code = 500


class InvalidProfileURL(LinkedInError):
    """The supplied input was not a usable LinkedIn profile URL / public id."""

    status_code = 400


class AuthError(LinkedInError):
    """LinkedIn rejected our session (expired/invalid cookie, or a login redirect)."""

    status_code = 502


class ProfileNotFound(LinkedInError):
    """The requested profile does not exist or is not visible to this session."""

    status_code = 404


class RateLimited(LinkedInError):
    """LinkedIn is rate-limiting the account/IP (HTTP 429 or the legacy 999)."""

    status_code = 429


class Checkpoint(LinkedInError):
    """LinkedIn issued a security checkpoint; the session needs manual re-verification."""

    status_code = 502
