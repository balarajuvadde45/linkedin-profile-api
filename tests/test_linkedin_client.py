import pytest
import threading

from app.errors import AuthError, InvalidProfileURL, ProfileNotFound
from app.linkedin_client import DASH_PROFILE_DECORATION, LinkedInClient, public_id_from_url


class _Response:
    status_code = 200
    headers = {}

    def json(self):
        return {"ok": True, "data": {"elements": ["urn:li:profile:1"]}}


class _EmptyResponse(_Response):
    def json(self):
        return {"data": {"elements": []}}


class _HTTPClient:
    def __init__(self):
        self.calls = []
        self.cookies = {"JSESSIONID": '"ajax:seed"'}
        self.headers = {"csrf-token": "ajax:seed"}

    def get(self, path, params=None):
        self.calls.append((path, params))
        return _Response()


class _RotatingCookieHTTPClient(_HTTPClient):
    def __init__(self):
        super().__init__()
        self.csrf_headers = []

    def get(self, path, params=None):
        self.csrf_headers.append(self.headers.get("csrf-token"))
        if len(self.csrf_headers) == 1:
            self.cookies["JSESSIONID"] = '"ajax:rotated"'
        return super().get(path, params=params)


def test_profile_uses_current_dash_endpoint():
    client = LinkedInClient.__new__(LinkedInClient)
    client._client = _HTTPClient()
    client._request_lock = threading.Lock()

    assert client.get_profile_view("williamhgates")["ok"] is True
    assert client._client.calls == [(
        "/identity/dash/profiles",
        {
            "q": "memberIdentity",
            "memberIdentity": "williamhgates",
            "decorationId": DASH_PROFILE_DECORATION,
        },
    )]


def test_empty_normalized_profile_is_not_treated_as_success():
    client = LinkedInClient.__new__(LinkedInClient)
    client._client = _HTTPClient()
    client._request_lock = threading.Lock()
    client._client.get = lambda path, params=None: _EmptyResponse()

    with pytest.raises(ProfileNotFound):
        client.get_profile_view("missing-profile")


def test_profile_url_rejects_lookalike_host():
    with pytest.raises(InvalidProfileURL):
        public_id_from_url("https://linkedin.com.attacker.example/in/test")


def test_full_cookie_header_configures_session_and_csrf():
    cookie_header = 'bcookie="device-cookie"; li_at=session-token; JSESSIONID="ajax:csrf123"'

    with LinkedInClient(cookie_header=cookie_header) as client:
        assert client._client.cookies.get("li_at") == "session-token"
        assert client._client.cookies.get("bcookie") == "device-cookie"
        assert client._client.cookies.get("JSESSIONID") == '"ajax:csrf123"'
        assert client._client.headers["csrf-token"] == "ajax:csrf123"


def test_full_cookie_header_takes_precedence_over_stale_pair():
    cookie_header = 'li_at=fresh-token; JSESSIONID="ajax:fresh"'

    with LinkedInClient(
        li_at="stale-token",
        jsessionid="ajax:stale",
        cookie_header=cookie_header,
    ) as client:
        assert client._client.cookies.get("li_at") == "fresh-token"
        assert client._client.cookies.get("JSESSIONID") == '"ajax:fresh"'
        assert client._client.headers["csrf-token"] == "ajax:fresh"


def test_voyager_redirect_explains_cookie_pairing():
    response = type("Response", (), {
        "status_code": 302,
        "headers": {"location": "https://www.linkedin.com/voyager/api/identity/dash/profiles"},
    })()

    with pytest.raises(AuthError, match="refresh LI_AT/JSESSIONID together"):
        LinkedInClient._raise_for_status(response)


def test_csrf_header_tracks_rotated_jsessionid_between_requests():
    client = LinkedInClient.__new__(LinkedInClient)
    client._client = _RotatingCookieHTTPClient()
    client._request_lock = threading.Lock()

    client.get_profile_view("first-profile")
    client.get_profile_view("second-profile")

    assert client._client.csrf_headers == ["ajax:seed", "ajax:rotated"]


def test_retired_skills_endpoint_is_not_called():
    client = LinkedInClient.__new__(LinkedInClient)
    client._client = _HTTPClient()

    assert client.get_skills("williamhgates") == {"elements": []}
    assert client._client.calls == []
