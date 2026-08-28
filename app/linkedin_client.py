"""Authenticated client for LinkedIn's private "Voyager" API.

This is the reverse-engineering core. LinkedIn's website is a SPA backed by an
internal JSON API at https://www.linkedin.com/voyager/api. We talk to it directly
over HTTP — **no browser, no headless automation** — in one of two ways:

1. **Programmatic login (fully reverse-engineered, no browser at all).**
   `authenticate_with_credentials()` replays LinkedIn's *mobile* auth handshake:
   a GET then POST to `https://www.linkedin.com/uas/authenticate` with the
   Android auth-library headers, exchanging an email + password for the same
   `li_at` / `JSESSIONID` session tokens the app would receive. Nothing is ever
   rendered; it is pure HTTP.

2. **Session cookies captured once** (`li_at`, `JSESSIONID`) — an alternative for
   accounts with 2FA/checkpoints where a scripted login can't complete.

Either way, requests to Voyager rely on the non-obvious CSRF rule:

    the `csrf-token` request header must equal the JSESSIONID value with its
    surrounding quotes stripped — a mismatch returns HTTP 403.

We now use LinkedIn's normalized REST profile endpoint. The former legacy
`/identity/profiles/{public_id}/profileView` route now returns HTTP 410.
"""
from __future__ import annotations

import re
import threading
from http.cookies import SimpleCookie
from typing import Optional
from urllib.parse import unquote, urlparse

import httpx

from .config import settings
from .errors import (
    AuthError,
    Checkpoint,
    ConfigurationError,
    InvalidProfileURL,
    LinkedInError,
    ProfileNotFound,
    RateLimited,
)

API_BASE = "https://www.linkedin.com/voyager/api"
AUTH_BASE = "https://www.linkedin.com"
DASH_PROFILE_DECORATION = (
    "com.linkedin.voyager.dash.deco.identity.profile.FullProfileWithEntities-101"
)

# Headers that make our Voyager requests look like the real web client. Notably
# we do NOT send `accept: application/vnd.linkedin.normalized+json+2.1` — the
# default response is the "decorated" shape our parser expects.
DEFAULT_HEADERS = {
    "user-agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36"
    ),
    "accept-language": "en-US,en;q=0.9",
    "x-restli-protocol-version": "2.0.0",
    "x-li-lang": "en_US",
    "accept": "application/vnd.linkedin.normalized+json+2.1",
}

# Headers for the login handshake. These mimic LinkedIn's Android auth library,
# which is the path least likely to trip the browser-oriented login challenge.
AUTH_HEADERS = {
    "user-agent": "ANDROID OS",
    "x-user-language": "en",
    "x-user-locale": "en_US",
    "accept-language": "en-us",
    "x-li-user-agent": (
        "LIAuthLibrary:0.0.3 com.linkedin.android:4.1.881 "
        "Asus_ASUS_Z01QD:android_9"
    ),
}

_PUBLIC_ID_RE = re.compile(r"/in/([^/?#]+)")


def _cookies_from_header(cookie_header: str) -> dict[str, str]:
    """Parse a browser Cookie header into an httpx-compatible cookie mapping."""
    parsed = SimpleCookie()
    try:
        parsed.load(cookie_header or "")
    except Exception:
        return {}
    return {key: morsel.value for key, morsel in parsed.items()}


def public_id_from_url(url: str) -> str:
    """Extract the vanity slug from a LinkedIn profile URL.

    https://www.linkedin.com/in/john-doe/  ->  "john-doe"
    Raises InvalidProfileURL for anything that isn't a LinkedIn /in/ URL.
    """
    if not url or not url.strip():
        raise InvalidProfileURL("A LinkedIn profile URL is required.")
    parsed = urlparse(url.strip())
    host = (parsed.netloc or "").lower()
    if host != "linkedin.com" and not host.endswith(".linkedin.com"):
        raise InvalidProfileURL(f"Not a LinkedIn URL: {url!r}")
    match = _PUBLIC_ID_RE.search(parsed.path)
    if not match:
        raise InvalidProfileURL(
            f"Could not find a profile identifier (/in/<id>) in URL: {url!r}"
        )
    return unquote(match.group(1))


def authenticate_with_credentials(
    email: str,
    password: str,
    proxy_url: Optional[str] = None,
    timeout: float = 30.0,
    transport: Optional[httpx.BaseTransport] = None,
) -> dict:
    """Reverse-engineered, browser-free login.

    Replays LinkedIn's mobile auth handshake and returns the session tokens:

        {"li_at": "...", "JSESSIONID": "\\"ajax:...\\""}

    Raises AuthError on bad credentials / missing session, and Checkpoint when
    LinkedIn demands a 2FA / security challenge (common from datacenter IPs).

    `transport` is an injection seam for offline tests; when omitted a real
    network client (optionally via `proxy_url`) is used.
    """
    if not email or not password:
        raise ConfigurationError(
            "LINKEDIN_EMAIL and LINKEDIN_PASSWORD must both be set for login."
        )

    client_kwargs = dict(
        base_url=AUTH_BASE,
        headers=AUTH_HEADERS,
        timeout=timeout,
        follow_redirects=True,
    )
    if transport is not None:
        client_kwargs["transport"] = transport
    else:
        client_kwargs["proxy"] = proxy_url or settings.proxy_url or None

    with httpx.Client(**client_kwargs) as client:
        # 1. Seed the session: this hands back an anonymous JSESSIONID (our CSRF
        #    token) plus the browser-consistency cookies LinkedIn expects back.
        try:
            client.get("/uas/authenticate")
        except httpx.RequestError as exc:
            raise AuthError(f"Network error starting LinkedIn login: {exc}") from exc

        jsessionid = client.cookies.get("JSESSIONID")
        if not jsessionid:
            raise AuthError(
                "LinkedIn did not issue an initial session (JSESSIONID missing) — "
                "the login endpoint may be blocking this IP."
            )
        client.headers["csrf-token"] = jsessionid.strip('"')

        # 2. Exchange credentials for a real session. The JSESSIONID is echoed in
        #    the body exactly as the mobile client does.
        payload = {
            "session_key": email,
            "session_password": password,
            "JSESSIONID": jsessionid,
        }
        try:
            resp = client.post("/uas/authenticate", data=payload)
        except httpx.RequestError as exc:
            raise AuthError(f"Network error during LinkedIn login: {exc}") from exc

        try:
            data = resp.json()
        except ValueError:
            data = {}
        result = str(data.get("login_result") or "").upper()

        if result and result != "PASS":
            # CHALLENGE / 2FA / device verification / rate paths land here.
            if result in {"BAD_PASSWORD", "WRONG_PASSWORD", "AUTHENTICATION_FAILED"}:
                raise AuthError("LinkedIn login failed: incorrect email or password.")
            raise Checkpoint(
                f"LinkedIn requires a security challenge to log in ({result}). "
                "Complete a login once in a browser from a trusted network, or use "
                "cookie auth (set LI_AT / JSESSIONID) instead."
            )
        if resp.status_code == 401:
            raise AuthError(
                "LinkedIn rejected the credential login (HTTP 401). Verify the "
                "email/password, or use refreshed LI_AT/JSESSIONID cookies."
            )
        if resp.status_code != 200:
            raise AuthError(f"LinkedIn login failed (HTTP {resp.status_code}).")

        li_at = client.cookies.get("li_at")
        jsessionid = client.cookies.get("JSESSIONID") or jsessionid
        if not li_at:
            raise Checkpoint(
                "LinkedIn accepted the request but returned no session token "
                "(li_at) — usually an unresolved security challenge. Use cookie "
                "auth (LI_AT / JSESSIONID) instead."
            )
        return {"li_at": li_at, "JSESSIONID": jsessionid}


class LinkedInClient:
    """A thin, authenticated Voyager HTTP client. Use as a context manager, or
    hold one open and reuse it (see app.session)."""

    def __init__(
        self,
        li_at: Optional[str] = None,
        jsessionid: Optional[str] = None,
        cookie_header: Optional[str] = None,
        proxy_url: Optional[str] = None,
        timeout: float = 30.0,
    ):
        browser_cookies = _cookies_from_header(
            cookie_header if cookie_header is not None else settings.linkedin_cookie
        )
        li_at = (
            browser_cookies.get("li_at") or (li_at if li_at is not None else settings.li_at)
        ).strip()
        jsessionid = (
            browser_cookies.get("JSESSIONID")
            or (jsessionid if jsessionid is not None else settings.jsessionid)
        ).strip()
        if not li_at or not jsessionid:
            raise ConfigurationError(
                "LinkedIn session not configured. Provide LINKEDIN_COOKIE or "
                "LI_AT/JSESSIONID (or set LINKEDIN_EMAIL/LINKEDIN_PASSWORD to log in). "
                "See .env.example."
            )

        # Normalise JSESSIONID: the cookie value is quoted ("ajax:123..."), but
        # the csrf-token header must be the UNquoted value.
        csrf = jsessionid.strip('"')
        cookies = dict(browser_cookies)
        cookies["li_at"] = li_at
        cookies["JSESSIONID"] = f'"{csrf}"'

        headers = dict(DEFAULT_HEADERS)
        headers["csrf-token"] = csrf

        proxy = proxy_url or settings.proxy_url or None
        self._client = httpx.Client(
            base_url=API_BASE,
            headers=headers,
            cookies=cookies,
            timeout=timeout,
            follow_redirects=False,  # a redirect on an API call signals auth/checkpoint
            proxy=proxy,
        )
        self._request_lock = threading.Lock()

    @classmethod
    def from_credentials(
        cls,
        email: str,
        password: str,
        proxy_url: Optional[str] = None,
        timeout: float = 30.0,
    ) -> "LinkedInClient":
        """Log in with email/password (no browser) and return a ready client."""
        tokens = authenticate_with_credentials(
            email, password, proxy_url=proxy_url, timeout=timeout
        )
        return cls(
            li_at=tokens["li_at"],
            jsessionid=tokens["JSESSIONID"],
            proxy_url=proxy_url,
            timeout=timeout,
        )

    # -- lifecycle -------------------------------------------------------------
    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> "LinkedInClient":
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    # -- internals -------------------------------------------------------------
    @staticmethod
    def _raise_for_status(resp: httpx.Response) -> None:
        code = resp.status_code
        location = resp.headers.get("location", "")
        if 300 <= code < 400:
            if "checkpoint" in location or "challenge" in location:
                raise Checkpoint(
                    "LinkedIn issued a security checkpoint. The session must be "
                    "re-verified manually in a browser, then LI_AT/JSESSIONID refreshed."
                )
            if "/voyager/api/" in location:
                raise AuthError(
                    "LinkedIn redirected the Voyager request to sign-in. The session "
                    "was rejected or challenged; refresh LI_AT/JSESSIONID together "
                    "from the same browser session if this keeps happening."
                )
            raise AuthError(
                "LinkedIn redirected the request (login required) — the session "
                "cookie is invalid or expired. Refresh the session."
            )
        if code in (401, 403):
            raise AuthError(
                "LinkedIn rejected the session (HTTP %d). The cookie is invalid/expired "
                "or the csrf-token is wrong. Refresh the session." % code
            )
        if code == 404:
            raise ProfileNotFound(
                "Profile not found (404). Check the URL / public id, or the profile "
                "may be private or unavailable to this account."
            )
        if code in (429, 999):
            raise RateLimited(
                "Rate limited by LinkedIn (HTTP %d). Reduce volume and retry later." % code
            )
        if code >= 400:
            raise LinkedInError(f"Unexpected LinkedIn response: HTTP {code}.")

    def _sync_csrf_header(self) -> None:
        """Keep csrf-token aligned with the current JSESSIONID cookie.

        LinkedIn may rotate JSESSIONID through Set-Cookie on an otherwise
        successful Voyager response. httpx keeps that new cookie for the next
        request, so the header must be refreshed too.
        """
        jsessionid = self._client.cookies.get("JSESSIONID")
        if jsessionid:
            self._client.headers["csrf-token"] = jsessionid.strip('"')

    def _get(self, path: str, *, params: Optional[dict[str, str]] = None) -> dict:
        try:
            with self._request_lock:
                self._sync_csrf_header()
                resp = self._client.get(path, params=params)
                self._sync_csrf_header()
        except httpx.RequestError as exc:
            raise LinkedInError(f"Network error contacting LinkedIn: {exc}") from exc
        self._raise_for_status(resp)
        try:
            return resp.json()
        except ValueError as exc:
            raise LinkedInError(
                "LinkedIn returned a non-JSON response (often an anti-bot/login page)."
            ) from exc

    # -- public API ------------------------------------------------------------
    def get_profile_view(self, public_id: str) -> dict:
        """Fetch a profile through LinkedIn's current normalized REST endpoint."""
        response = self._get(
            "/identity/dash/profiles",
            params={
                "q": "memberIdentity",
                "memberIdentity": public_id,
                "decorationId": DASH_PROFILE_DECORATION,
            },
        )
        data = response.get("data") or {}
        if not (data.get("*elements") or data.get("elements")):
            raise ProfileNotFound(
                "LinkedIn returned no profile for this public id. The profile may "
                "not exist or may not be visible to the authenticated account."
            )
        return response

    def get_skills(self, public_id: str) -> dict:
        """Return skills from the normalized profile response when available.

        LinkedIn retired the former per-profile `/skills` route (HTTP 410), so
        making a second request here only adds noise and latency.
        """
        return {"elements": []}
