from fastapi.testclient import TestClient

import app.main as main


def test_health_and_input_validation():
    client = TestClient(main.app)
    assert client.get("/health").status_code == 200
    assert client.get("/profile").status_code == 400
    assert client.get("/profile", params={"url": "https://example.com/in/test"}).status_code == 400


def test_profile_route_returns_structured_payload(monkeypatch):
    monkeypatch.setattr(main, "_fetch_profile_data", lambda pid: (
        {
            "profile": {
                "firstName": "Ada",
                "lastName": "Lovelace",
                "headline": "Mathematician",
                "miniProfile": {"publicIdentifier": pid, "entityUrn": "urn:li:profile:1"},
            }
        },
        {"elements": [{"name": "Mathematics"}]},
    ))
    main._cache.clear()

    response = TestClient(main.app).get(
        "/profile", params={"url": "https://www.linkedin.com/in/ada-lovelace/"}
    )

    assert response.status_code == 200
    body = response.json()
    assert body["public_id"] == "ada-lovelace"
    assert body["profile"]["full_name"] == "Ada Lovelace"
    assert body["profile"]["skills"] == ["Mathematics"]


def test_cookie_mode_uses_fresh_linkedin_client_per_lookup(monkeypatch):
    created_for = []

    class FakeLinkedInClient:
        def __init__(self, li_at, jsessionid, cookie_header=""):
            self.profile_id = None
            created_for.append((li_at, jsessionid, cookie_header))

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return None

        def get_profile_view(self, pid):
            self.profile_id = pid
            return {
                "profile": {
                    "firstName": pid,
                    "lastName": "User",
                    "miniProfile": {"publicIdentifier": pid},
                }
            }

        def get_skills(self, pid):
            return {"elements": []}

    monkeypatch.setattr(main.settings, "li_at", "token")
    monkeypatch.setattr(main.settings, "jsessionid", "ajax:csrf")
    monkeypatch.setattr(main, "LinkedInClient", FakeLinkedInClient)
    main._cache.clear()

    client = TestClient(main.app)
    assert client.get("/profile", params={"public_id": "first"}).status_code == 200
    assert client.get("/profile", params={"public_id": "second"}).status_code == 200

    assert created_for == [
        ("token", "ajax:csrf", ""),
        ("token", "ajax:csrf", ""),
    ]
