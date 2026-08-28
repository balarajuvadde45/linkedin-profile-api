"""Offline tests for the reverse-engineered credential login.

These use httpx.MockTransport to simulate LinkedIn's /uas/authenticate handshake,
so they run with no network and no real credentials.
"""
from __future__ import annotations

import httpx
import pytest

from app.errors import AuthError, Checkpoint, ConfigurationError
from app.linkedin_client import authenticate_with_credentials


def _transport(post_response: httpx.Response) -> httpx.MockTransport:
    """Build a transport: GET seeds JSESSIONID, POST returns the given response."""

    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "GET" and request.url.path == "/uas/authenticate":
            return httpx.Response(
                200,
                headers=[("set-cookie", 'JSESSIONID="ajax:seed123"; Path=/')],
            )
        if request.method == "POST" and request.url.path == "/uas/authenticate":
            return post_response
        return httpx.Response(404)

    return httpx.MockTransport(handler)


def test_successful_login_returns_session_tokens():
    post_ok = httpx.Response(
        200,
        json={"login_result": "PASS"},
        headers=[("set-cookie", "li_at=REAL_SESSION_TOKEN; Path=/")],
    )
    tokens = authenticate_with_credentials(
        "user@example.com", "hunter2", transport=_transport(post_ok)
    )
    assert tokens["li_at"] == "REAL_SESSION_TOKEN"
    assert "ajax:seed123" in tokens["JSESSIONID"]


def test_bad_password_raises_auth_error():
    post_bad = httpx.Response(200, json={"login_result": "BAD_PASSWORD"})
    with pytest.raises(AuthError):
        authenticate_with_credentials(
            "user@example.com", "wrong", transport=_transport(post_bad)
        )


def test_challenge_raises_checkpoint():
    post_challenge = httpx.Response(200, json={"login_result": "CHALLENGE"})
    with pytest.raises(Checkpoint):
        authenticate_with_credentials(
            "user@example.com", "hunter2", transport=_transport(post_challenge)
        )


def test_401_challenge_raises_checkpoint():
    post_challenge = httpx.Response(
        401,
        json={"login_result": "CHALLENGE"},
    )
    with pytest.raises(Checkpoint):
        authenticate_with_credentials(
            "user@example.com", "hunter2", transport=_transport(post_challenge)
        )


def test_pass_without_li_at_raises_checkpoint():
    # login_result says PASS but no li_at cookie set → treat as unresolved challenge.
    post_no_token = httpx.Response(200, json={"login_result": "PASS"})
    with pytest.raises(Checkpoint):
        authenticate_with_credentials(
            "user@example.com", "hunter2", transport=_transport(post_no_token)
        )


def test_missing_credentials_raises_configuration_error():
    with pytest.raises(ConfigurationError):
        authenticate_with_credentials("", "")
