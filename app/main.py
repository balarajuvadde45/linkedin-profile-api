"""FastAPI application exposing the LinkedIn Profile API.

Routes:
    GET /health          liveness probe (no auth)
    GET /profile         fetch a profile as structured JSON
    GET /docs            interactive OpenAPI docs (FastAPI built-in)

The /profile route runs as a sync function so FastAPI executes it in a
threadpool. That is safe for the synchronous httpx client and a small sleep for
polite jitter without blocking the event loop.
"""
from __future__ import annotations

import logging
import random
import time
from datetime import datetime, timezone
from typing import Optional

from fastapi import FastAPI, Header, HTTPException, Query

from .config import settings
from .errors import AuthError, ConfigurationError, InvalidProfileURL, LinkedInError
from .linkedin_client import LinkedInClient, public_id_from_url
from .parser import parse_profile
from .schemas import ErrorResponse, ProfileResponse
from .session import get_client, reset_client

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s %(message)s",
)
logger = logging.getLogger("linkedin_profile_api")

app = FastAPI(
    title="LinkedIn Profile API",
    version="1.0.0",
    description=(
        "Accepts a LinkedIn profile URL and returns the profile as structured "
        "JSON, by calling LinkedIn's internal Voyager API with an authenticated "
        "session. For educational/demonstration use only - see the README's "
        "'Known limitations' and 'Legal' sections."
    ),
)

# Tiny in-memory TTL cache. This avoids re-hitting LinkedIn for repeat requests
# during a demo and reduces account risk. Keyed by lowercased public id.
_cache: dict[str, tuple[float, dict]] = {}


def _cache_get(key: str) -> Optional[dict]:
    item = _cache.get(key)
    if not item:
        return None
    stored_at, value = item
    if time.time() - stored_at > settings.cache_ttl:
        _cache.pop(key, None)
        return None
    return value


def _cache_set(key: str, value: dict) -> None:
    _cache[key] = (time.time(), value)


def _require_api_key(x_api_key: Optional[str]) -> None:
    """Enforce the X-API-Key header only when an API_KEY is configured."""
    if settings.api_key and x_api_key != settings.api_key:
        raise HTTPException(status_code=401, detail="Invalid or missing X-API-Key.")


def _fetch_with_cookie_session(pid: str) -> tuple[dict, dict]:
    """Fetch one profile using a fresh HTTP client from the configured cookies.

    A copied LI_AT/JSESSIONID pair is already an authenticated browser session.
    Reusing a process-wide httpx client lets LinkedIn response cookies mutate
    later profile requests. A short-lived client keeps each profile lookup
    anchored to the original environment cookies.
    """
    with LinkedInClient(
        li_at=settings.li_at or None,
        jsessionid=settings.jsessionid or None,
        cookie_header=settings.linkedin_cookie,
    ) as client:
        profile_view = client.get_profile_view(pid)
        skills_json = client.get_skills(pid)
    return profile_view, skills_json


def _fetch_profile_data(pid: str) -> tuple[dict, dict]:
    """Fetch normalized profile data and skills.

    Cookie mode uses a fresh client per profile lookup. Credential mode keeps a
    shared client because logging in on every request is challenge-prone.
    """
    if settings.linkedin_cookie or (settings.li_at and settings.jsessionid):
        try:
            return _fetch_with_cookie_session(pid)
        except AuthError:
            logger.info("cookie session rejected; retrying once with a fresh client")
            time.sleep(1.0)
            return _fetch_with_cookie_session(pid)

    client = get_client()
    try:
        profile_view = client.get_profile_view(pid)
        time.sleep(random.uniform(0.5, 1.5))
        skills_json = client.get_skills(pid)
    except AuthError:
        logger.info("session rejected; re-authenticating and retrying once")
        reset_client()
        client = get_client()
        profile_view = client.get_profile_view(pid)
        time.sleep(random.uniform(0.5, 1.5))
        skills_json = client.get_skills(pid)
    return profile_view, skills_json


@app.get("/health", tags=["meta"])
def health() -> dict:
    """Liveness and whether the LinkedIn session is configured."""
    return {"status": "ok", "configured": settings.is_configured}


@app.get(
    "/profile",
    response_model=ProfileResponse,
    responses={
        400: {"model": ErrorResponse},
        401: {"model": ErrorResponse},
        404: {"model": ErrorResponse},
        429: {"model": ErrorResponse},
        500: {"model": ErrorResponse},
        502: {"model": ErrorResponse},
    },
    tags=["profile"],
)
def get_profile(
    url: Optional[str] = Query(
        None,
        description="LinkedIn profile URL, e.g. https://www.linkedin.com/in/williamhgates/",
        examples=["https://www.linkedin.com/in/williamhgates/"],
    ),
    public_id: Optional[str] = Query(
        None,
        description="LinkedIn public identifier (vanity slug); alternative to `url`.",
        examples=["williamhgates"],
    ),
    x_api_key: Optional[str] = Header(None),
):
    """Fetch a LinkedIn profile as structured JSON.

    Provide either `url` or `public_id`.
    """
    _require_api_key(x_api_key)

    if not url and not public_id:
        raise HTTPException(status_code=400, detail="Provide either `url` or `public_id`.")
    if url and public_id:
        raise HTTPException(
            status_code=400,
            detail="Provide either `url` or `public_id`, not both.",
        )

    try:
        pid = public_id or public_id_from_url(url)  # type: ignore[arg-type]
    except InvalidProfileURL as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)

    cache_key = pid.lower()
    cached = _cache_get(cache_key)
    if cached is not None:
        logger.info("cache hit for public_id=%s", pid)
        return cached

    logger.info("fetching profile public_id=%s", pid)
    try:
        profile_view, skills_json = _fetch_profile_data(pid)
    except ConfigurationError as exc:
        logger.error("configuration error: %s", exc.message)
        raise HTTPException(status_code=exc.status_code, detail=exc.message)
    except LinkedInError as exc:
        logger.warning("linkedin error for public_id=%s: %s", pid, exc.message)
        raise HTTPException(status_code=exc.status_code, detail=exc.message)

    profile, meta = parse_profile(profile_view, skills_json)
    response = ProfileResponse(
        input_url=url,
        public_id=meta.get("public_id") or pid,
        urn_id=meta.get("urn_id"),
        fetched_at=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        profile=profile,
    )
    payload = response.model_dump()
    _cache_set(cache_key, payload)
    return payload
