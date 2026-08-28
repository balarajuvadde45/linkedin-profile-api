# LinkedIn Profile API

A hosted HTTPS API that accepts a **LinkedIn profile URL** and returns most of
the information on that profile page as **structured JSON** — name, headline,
location, about, full experience, education, skills, certifications, languages,
and profile images.

It works by **reverse-engineering LinkedIn's internal "Voyager" API** (the
private JSON backend that powers linkedin.com itself) and calling it **directly
over HTTP — no browser, no headless automation** — with an authenticated
session, because LinkedIn's *official* API cannot return arbitrary third-party
profiles (see [Approach](#approach)).

> ⚠️ **For educational / demonstration purposes only.** This uses an
> undocumented API and violates LinkedIn's Terms of Service. See
> [Known limitations](#known-limitations) and [Legal & ethics](#legal--ethics).

---

## Live demo

```
Base URL:  https://<your-app>.onrender.com
Docs:      https://<your-app>.onrender.com/docs
```

> Replace `<your-app>` after deploying (see [Deployment](#deployment)).

Example:

```bash
curl "https://<your-app>.onrender.com/profile?url=https://www.linkedin.com/in/williamhgates/"
```

---

## Features

- `GET /profile?url=...` → full profile as JSON.
- **Nested schema** (arrays for experience / education / skills / certifications
  / languages) — richer than the Phantombuster reference, which flattens
  experience & education to the two most recent and omits certifications and
  languages.
- **Two auth modes:** (a) **programmatic login** — a direct HTTP replay of
  LinkedIn's private mobile auth handshake; (b) **session cookies** (`li_at` +
  `JSESSIONID`) captured once from a manually authenticated browser session.
  Cookie mode is the reliable option when LinkedIn requires device verification.
- Auto-generated interactive API docs at `/docs` (OpenAPI).
- Optional API-key protection, optional outbound proxy, in-memory caching, and
  polite request jitter.
- Graceful, typed error responses (invalid URL, not found, rate limited, expired
  session, security checkpoint).
- Offline unit tests for the parser (no credentials needed to run them).

---

## Authentication note

Credential login uses a private LinkedIn endpoint and may return a security
challenge (device verification or 2FA), especially from a new machine or cloud
IP. For a hosted demo, use fresh `LI_AT` and `JSESSIONID` values captured from
an authenticated session. The API itself still calls Voyager directly over HTTP
and does not automate a browser. Never commit or share these cookie values.

## How it works (high level)

```
GET /profile?url=https://www.linkedin.com/in/<slug>/
      │
      ├─ parse the public id (vanity slug) from the URL
      │
      ├─ auth (once, then reused):  email + password → POST /uas/authenticate → li_at
      │                             (or: li_at + JSESSIONID captured directly)
      │
      ├─ LinkedInClient  (authenticated httpx session — pure HTTP, no browser)
      │     cookies:  li_at, JSESSIONID
      │     header:   csrf-token = JSESSIONID without quotes   ← the key trick
      │        │
      │        ├─ GET /voyager/api/identity/dash/profiles?q=memberIdentity&...
      │        └─ GET /voyager/api/identity/profiles/{slug}/skills
      │
      └─ parser: Voyager Rest.li JSON → clean nested JSON schema → response
```

---

## Setup (local)

**Prerequisites:** Python 3.11+ and a LinkedIn account. Authentication uses one
of two modes (below) — **choose one** and put the values in `.env`.

```bash
# 1. Clone
git clone https://github.com/<you>/linkedin-profile-api.git
cd linkedin-profile-api

# 2. Create a virtualenv and install deps
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt

# 3. Configure secrets
cp .env.example .env
# ...then edit .env with ONE of the auth modes below
```

### Auth mode B — programmatic login (direct HTTP; challenge-prone)

Put the account credentials in `.env`; the app logs in over raw HTTP on first
use and reuses the session:

```
LINKEDIN_EMAIL=you@example.com
LINKEDIN_PASSWORD=your-password
```

This is the **purely reverse-engineered** path — no cookie copying, no browser.
Caveat: if the account has 2FA enabled, or LinkedIn issues a device/security
challenge (common from datacenter IPs), a scripted login can't complete
non-interactively — use mode A instead, or route through a residential
`PROXY_URL`.

### Auth mode A — session cookies (recommended for a hosted demo; takes precedence if set)

1. Log in to LinkedIn in Chrome.
2. **DevTools** (F12) → **Application** → **Storage** → **Cookies** →
   `https://www.linkedin.com`.
3. Copy the **Value** of:
   - **`li_at`** → `LI_AT` in `.env`
   - **`JSESSIONID`** (looks like `ajax:1234567890123456789`) → `JSESSIONID` in
     `.env` (with or without the surrounding quotes; the app normalises it).

### Run it

```bash
uvicorn app.main:app --reload
# → http://127.0.0.1:8000   (docs at /docs)
```

```bash
curl "http://127.0.0.1:8000/profile?url=https://www.linkedin.com/in/williamhgates/"
```

---

## API documentation

### `GET /profile`

Fetch a profile as structured JSON.

| Query param | Required | Description |
|-------------|----------|-------------|
| `url`       | one of   | Full LinkedIn profile URL, e.g. `https://www.linkedin.com/in/williamhgates/` |
| `public_id` | one of   | The vanity slug alone, e.g. `williamhgates` (alternative to `url`) |

| Header      | Required | Description |
|-------------|----------|-------------|
| `X-API-Key` | only if the server sets `API_KEY` | Must match the configured key |

**Example response** (`200 OK`):

```json
{
  "input_url": "https://www.linkedin.com/in/williamhgates/",
  "public_id": "williamhgates",
  "urn_id": "ACoAAA...",
  "fetched_at": "2026-08-27T10:30:00Z",
  "profile": {
    "first_name": "Bill",
    "last_name": "Gates",
    "full_name": "Bill Gates",
    "headline": "Co-chair, Gates Foundation",
    "summary": "Co-chair of the Gates Foundation. Founder of Breakthrough Energy...",
    "location": { "name": "Seattle, Washington, United States", "country": "United States" },
    "industry": "Philanthropy",
    "profile_picture_url": "https://media.licdn.com/dms/image/.../800_800/profile.jpg",
    "background_image_url": "https://media.licdn.com/dms/image/.../1400_350/bg.jpg",
    "experience": [
      {
        "title": "Co-chair",
        "company": "Bill & Melinda Gates Foundation",
        "company_url": "https://www.linkedin.com/company/bill-&-melinda-gates-foundation/",
        "company_logo_url": "https://media.licdn.com/dms/image/.../logo.png",
        "location": "Seattle, WA",
        "start_date": "2000-01",
        "end_date": null,
        "is_current": true,
        "description": "..."
      }
    ],
    "education": [
      {
        "school": "Harvard University",
        "degree": null,
        "field_of_study": null,
        "start_date": "1973",
        "end_date": "1975",
        "description": null,
        "school_url": null
      }
    ],
    "skills": ["Philanthropy", "Software", "Global Health"],
    "certifications": [],
    "languages": [ { "name": "English", "proficiency": "Native or bilingual" } ]
  }
}
```

Fields are returned **when available** — missing/private sections come back as
`null` or `[]` rather than causing an error.

**Error responses** (JSON body `{ "detail": "..." }`):

| Status | When |
|--------|------|
| `400`  | Missing input, or the URL isn't a LinkedIn `/in/<id>` URL |
| `401`  | `X-API-Key` required but missing/wrong |
| `404`  | Profile not found / not visible to the session |
| `429`  | Rate-limited by LinkedIn (HTTP 429 or legacy 999) |
| `500`  | Server not configured (no auth: set `LINKEDIN_EMAIL`/`PASSWORD` or `LI_AT`/`JSESSIONID`) |
| `502`  | Session expired/invalid, security checkpoint, or upstream error |

### `GET /health`

Liveness probe. Returns `{ "status": "ok", "configured": <bool> }`.

---

## Approach

**Goal:** URL in → full third-party profile out. This is deliberately *not*
possible with LinkedIn's official API, so the interesting part is finding the
path that is.

1. **The official API is a dead end (on purpose).** *Sign In with LinkedIn*
   (OpenID Connect) only returns the *logged-in* user's `name`, `picture` and
   `email` — no headline, experience, education, etc. — and only for someone who
   OAuth-authorized *your* app. There is no official "profile-by-URL" endpoint;
   the richer partner programs are gated and still don't expose one.

2. **The website talks to a private API.** linkedin.com is a single-page app.
   Watching the browser's network traffic on a profile page reveals calls to
   `https://www.linkedin.com/voyager/api/...` returning JSON — LinkedIn's
   internal **Voyager** (Rest.li) backend. The profile page is assembled from
   these responses client-side.

3. **One endpoint does most of the work.**
    `GET /voyager/api/identity/dash/profiles` returns normalized profile data and
   headline, about, location, industry, **full** experience (`positionView`),
   education (`educationView`), languages (`languageView`), certifications
   (`certificationView`) and image objects in a single call. **Skills** live on a
   separate `/skills` endpoint. The `{public_id}` is exactly the vanity slug from
   the `/in/<slug>` URL.

4. **Authentication = replicating a logged-in session — without a browser.**
   The API needs the same session tokens the LinkedIn app holds: `li_at` (the
   session token) and `JSESSIONID`. The API has two ways to obtain or receive
   them:
   - **Programmatic login (the fully reverse-engineered path).** We replay
     LinkedIn's *mobile* auth handshake: a GET then POST to
     `https://www.linkedin.com/uas/authenticate` carrying the Android
     auth-library headers (`x-li-user-agent: LIAuthLibrary...`, `user-agent:
     ANDROID OS`) with `session_key` / `session_password` in the body. LinkedIn
     replies `login_result: PASS` and sets the `li_at` cookie — the exact tokens
     the app would receive. No page is ever rendered; it is pure HTTP.
   - **Captured cookies** as a fallback for accounts where 2FA or a security
     checkpoint blocks a scripted login.

   Once authenticated, every Voyager call obeys the non-obvious rule that trips
   up most first attempts: the **`csrf-token` request header must equal the
   `JSESSIONID` value with its surrounding quotes stripped** — otherwise every
   call returns `403`. We also send a realistic `user-agent`,
   `x-restli-protocol-version: 2.0.0` and `x-li-lang`. The session is
   established **once and reused** across requests — re-logging-in on every
   request is the fastest way to get an account flagged.

5. **Stability choice: REST over GraphQL.** LinkedIn also exposes newer GraphQL
   "Dash" endpoints, but they require a `queryId` hash that **rotates on almost
   every LinkedIn web deploy** — the #1 cause of scraper breakage. The legacy
   normalized REST profile endpoint avoids embedding a rotating GraphQL query id,
   but LinkedIn can still change or restrict this undocumented API.

6. **Parsing.** The Voyager response is a decorated Rest.li object. `parser.py`
   maps it into a clean, nested schema, assembling image URLs from
   `VectorImage` objects (`rootUrl` + the largest `artifacts[].fileIdentifying
   UrlPathSegment`) and formatting `timePeriod` objects into `YYYY`/`YYYY-MM`.
   It's written defensively so private/absent sections degrade gracefully.

---

## Project structure

```
app/
├─ main.py            # FastAPI app: routes, API-key guard, cache, jitter, error mapping
├─ config.py          # env/settings via pydantic-settings
├─ linkedin_client.py # Voyager client + browser-free login + URL→public_id parsing
├─ session.py         # process-wide authenticated session (log in once, reuse)
├─ parser.py          # Voyager Rest.li JSON → response schema
├─ schemas.py         # pydantic response models
└─ errors.py          # typed exceptions with HTTP status codes
tests/
├─ test_parser.py     # offline parser tests (no credentials required)
├─ test_auth.py       # offline login-flow tests (mocked transport)
└─ fixtures/          # representative profileView.json / skills.json
render.yaml           # Render deployment blueprint (no secret values)
.env.example          # documents required env vars (no values)
```

---

## Deployment (Render)

1. Push this repo to **GitHub** (public). Confirm `.env` is **not** committed.
2. On [Render](https://render.com): **New → Blueprint**, connect the repo. Render
   reads `render.yaml` and creates the web service. *(Or **New → Web Service**
   with build `pip install -r requirements.txt` and start
   `uvicorn app.main:app --host 0.0.0.0 --port $PORT`.)*
3. In the service's **Environment** settings, add the secret **values** for your
   chosen auth mode: `LINKEDIN_EMAIL` + `LINKEDIN_PASSWORD`, **or** `LI_AT` +
   `JSESSIONID`; optionally `API_KEY` / `PROXY_URL`.
4. Deploy. Verify:
   ```bash
   curl https://<your-app>.onrender.com/health
   curl "https://<your-app>.onrender.com/profile?url=https://www.linkedin.com/in/williamhgates/"
   ```
5. Put the live URL in the [Live demo](#live-demo) section above.

> Render's free tier spins down after ~15 min idle (≈1 min cold start) and has
> 512 MB RAM — fine for this lightweight HTTP client (no browser). A cron/uptime
> pinger to `/health` keeps it warm.

---

## Security

- Secrets are read **only** from environment variables (locally via a
  git-ignored `.env`; in production via Render's secret store).
- `.gitignore` excludes `.env`; only `.env.example` (keys, no values) is
  committed. `render.yaml` marks secret env vars `sync: false`.
- Cookie values are **never logged**.
- Optional `X-API-Key` prevents strangers from draining the shared LinkedIn
  session once the URL is public.

---

## Testing

```bash
pytest -q
```

The parser tests run fully offline against saved fixtures, so no LinkedIn
credentials or network access are needed for CI.

---

## Known limitations

- **Terms of Service:** uses LinkedIn's undocumented internal API and an
  authenticated session cookie — this violates the LinkedIn User Agreement
  (§8.2: no scraping, no automated access, no using another session/cookie).
  **Educational/demo use only; not for production or commercial use.**
- **Account risk:** automated access can get an account **restricted or
  permanently banned**. Prefer a **dedicated / secondary account** over one you
  can't afford to lose; keep volume low and rely on the built-in jitter/caching.
- **Programmatic login is challenge-prone:** LinkedIn often answers a scripted
  login with a 2FA / device-verification checkpoint — especially the first time
  from a new IP or a datacenter (Render). The API surfaces this as a clear
  `502`; fall back to cookie auth (mode A) or a residential `PROXY_URL`.
  Disabling 2FA just to force a scripted login weakens the account's security —
  cookie auth is usually the safer choice for a hosted demo.
- **Datacenter IPs get blocked:** cloud provider IPs (incl. Render) are often
  flagged; you may hit a sign-in wall or `999`. Set `PROXY_URL` to a
  (residential) proxy if so.
- **Cookie lifecycle:** `li_at` expires and is invalidated by logout, password
  change, or a security checkpoint → the session must be re-captured and the env
  var refreshed. The API surfaces this clearly as a `502` with an actionable
  message.
- **2FA / checkpoints** can interrupt a session mid-use (returned as a
  checkpoint error).
- **Endpoint drift:** LinkedIn can change response shapes at any time; using the
  normalized REST endpoint minimises but doesn't eliminate this.
- **Coverage:** some fields (e.g. exact connections/followers) depend on privacy
  and may be absent. `school_url` is often not present in the Voyager payload.
- **Throughput:** a single account/IP is the bottleneck; there's no horizontal
  scaling built in.
- **Compliant alternatives:** LinkedIn's official partner APIs, or managed data
  providers (e.g. Bright Data, Scrapfly), which shift the risk off your own
  account and infrastructure.

---

## Legal & ethics

LinkedIn's User Agreement prohibits scraping and automated access. In *hiQ Labs
v. LinkedIn*, the Ninth Circuit found that scraping **public** data likely isn't
a *Computer Fraud and Abuse Act* violation — but the district court later held
that hiQ had **breached LinkedIn's User Agreement** as a contract matter, and the
parties settled. Authenticated scraping with a copied session cookie is a weaker
position than hiQ's public-data facts. This project is a technical demonstration;
do not use it against real profiles at scale or for any commercial purpose.

## Tech stack

Python · FastAPI · httpx · Pydantic · Uvicorn · pytest · Render.

## License

[MIT](LICENSE).
