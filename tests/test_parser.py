"""Offline unit tests for the Voyager JSON -> schema parser.

These run without any live LinkedIn access or credentials, against saved
fixtures that mirror the real `profileView` / `skills` response shapes.
"""
import json
from pathlib import Path

from app.parser import parse_profile

FIXTURES = Path(__file__).parent / "fixtures"


def _load(name: str) -> dict:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def test_core_identity_fields():
    profile, meta = parse_profile(_load("profileView.json"), _load("skills.json"))

    assert profile.first_name == "Ada"
    assert profile.last_name == "Lovelace"
    assert profile.full_name == "Ada Lovelace"
    assert profile.headline == "Principal Engineer at Analytical Engines"
    assert profile.summary.startswith("Mathematician")
    assert profile.industry == "Software Development"
    assert profile.location.name == "London, England, United Kingdom"
    assert profile.location.country == "United Kingdom"

    assert meta["public_id"] == "ada-lovelace"
    assert meta["urn_id"] == "ACoAAABExample123"


def test_images_pick_largest_artifact():
    profile, _ = parse_profile(_load("profileView.json"), _load("skills.json"))
    assert (
        profile.profile_picture_url
        == "https://media.licdn.com/dms/image/v2/profile/800_800/profile.jpg"
    )
    assert (
        profile.background_image_url
        == "https://media.licdn.com/dms/image/v2/bg/1400_350/bg.jpg"
    )


def test_experience_is_nested_with_current_flag():
    profile, _ = parse_profile(_load("profileView.json"), _load("skills.json"))
    assert len(profile.experience) == 2

    current = profile.experience[0]
    assert current.title == "Principal Engineer"
    assert current.company == "Analytical Engines"
    assert current.company_url == "https://www.linkedin.com/company/analytical-engines/"
    assert current.company_logo_url == (
        "https://media.licdn.com/dms/image/v2/company/200_200/logo.png"
    )
    assert current.start_date == "2021-06"
    assert current.end_date is None
    assert current.is_current is True

    previous = profile.experience[1]
    assert previous.is_current is False
    assert previous.start_date == "2017-01"
    assert previous.end_date == "2021-05"


def test_education_languages_certifications_skills():
    profile, _ = parse_profile(_load("profileView.json"), _load("skills.json"))

    edu = profile.education[0]
    assert edu.school == "University of London"
    assert edu.degree == "BSc"
    assert edu.field_of_study == "Mathematics"
    assert edu.start_date == "1832"
    assert edu.end_date == "1835"

    assert [lang.name for lang in profile.languages] == ["English", "French"]
    assert profile.languages[0].proficiency == "Native or bilingual"
    assert profile.languages[1].proficiency == "Professional working"

    cert = profile.certifications[0]
    assert cert.name == "Certified Analytical Programmer"
    assert cert.authority == "Royal Society"
    assert cert.license_number == "RS-1843"
    assert cert.start_date == "1843-10"

    assert profile.skills == ["Algorithms", "Mathematics", "Distributed Systems", "Analytical Engines"]


def test_empty_input_degrades_gracefully():
    profile, meta = parse_profile({}, None)
    assert profile.full_name is None
    assert profile.experience == []
    assert profile.education == []
    assert profile.skills == []
    assert profile.certifications == []
    assert profile.languages == []
    assert meta["urn_id"] is None
    assert meta["public_id"] is None


def test_normalized_dash_profile_is_supported():
    response = {
        "data": {"*elements": ["urn:li:fsd_profile:ACoAA1"]},
        "included": [
            {
                "$type": "com.linkedin.voyager.dash.identity.profile.Profile",
                "entityUrn": "urn:li:fsd_profile:ACoAA1",
                "publicIdentifier": "ada-lovelace",
                "firstName": "Ada",
                "lastName": "Lovelace",
                "headline": {"text": "Mathematician", "attributes": []},
                "summary": {"text": "About Ada", "attributes": []},
                "*profilePositionGroups": "urn:li:collection:groups",
                "*profileCertifications": "urn:li:collection:certifications",
                "*profileLanguages": "urn:li:collection:languages",
                "*profileSkills": "urn:li:collection:skills",
            },
            {"entityUrn": "urn:li:collection:groups", "*elements": ["urn:li:group:1"]},
            {"entityUrn": "urn:li:group:1", "*profilePositionInPositionGroup": "urn:li:collection:positions"},
            {"entityUrn": "urn:li:collection:positions", "*elements": ["urn:li:position:1"]},
            {
                "entityUrn": "urn:li:position:1",
                "title": {"text": "Chief Scientist", "attributes": []},
                "companyName": "Analytical Engines",
                "dateRange": {"start": {"year": 1842}},
            },
            {"entityUrn": "urn:li:collection:certifications", "*elements": ["urn:li:cert:1"]},
            {"entityUrn": "urn:li:cert:1", "name": "Certified Programmer", "authority": "Royal Society"},
            {"entityUrn": "urn:li:collection:languages", "*elements": ["urn:li:lang:1"]},
            {"entityUrn": "urn:li:lang:1", "name": "English", "proficiency": "NATIVE_OR_BILINGUAL"},
            {"entityUrn": "urn:li:collection:skills", "*elements": ["urn:li:skill:1"]},
            {"entityUrn": "urn:li:skill:1", "name": "Mathematics"},
        ],
    }

    profile, meta = parse_profile(response)

    assert profile.full_name == "Ada Lovelace"
    assert profile.headline == "Mathematician"
    assert profile.experience[0].title == "Chief Scientist"
    assert profile.experience[0].start_date == "1842"
    assert profile.experience[0].is_current is True
    assert profile.certifications[0].name == "Certified Programmer"
    assert profile.languages[0].proficiency == "Native or bilingual"
    assert profile.skills == ["Mathematics"]
    assert meta["public_id"] == "ada-lovelace"
