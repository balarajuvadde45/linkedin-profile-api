"""Translate LinkedIn's Voyager profile (+ `skills`) JSON into our schema.

The Voyager `profileView` response is a "decorated" Rest.li object whose
top-level keys are:
    profile          -> firstName/lastName/headline/summary/industryName/
                        locationName/geoCountryName + nested miniProfile{...}
    positionView     -> {elements: [ ...experience... ]}
    educationView    -> {elements: [ ...education... ]}
    languageView     -> {elements: [ ...languages... ]}
    certificationView-> {elements: [ ...certifications... ]}
Skills come from a separate endpoint: {elements: [{name: ...}, ...]}.

Images are `com.linkedin.common.VectorImage` objects: a `rootUrl` plus an
`artifacts` list; the final URL is rootUrl + a chosen artifact's
`fileIdentifyingUrlPathSegment`.

The parser is deliberately defensive — every access is guarded so missing or
private sections yield null / [] instead of raising.
"""
from __future__ import annotations

from typing import Any, Optional

from .schemas import (
    Certification,
    Education,
    Experience,
    Language,
    Location,
    Profile,
)

_VECTOR_KEY = "com.linkedin.common.VectorImage"

_PROFICIENCY = {
    "NATIVE_OR_BILINGUAL": "Native or bilingual",
    "FULL_PROFESSIONAL": "Full professional",
    "PROFESSIONAL_WORKING": "Professional working",
    "LIMITED_WORKING": "Limited working",
    "ELEMENTARY": "Elementary",
}


def _id_from_urn(urn: Optional[str]) -> Optional[str]:
    """'urn:li:fs_miniProfile:ACoAAA...' -> 'ACoAAA...'."""
    if not urn:
        return None
    return urn.rsplit(":", 1)[-1] or None


def _format_date(date: Optional[dict]) -> Optional[str]:
    """LinkedIn dates are {'month': M, 'year': Y} (month may be absent)."""
    if not date:
        return None
    year = date.get("year")
    month = date.get("month")
    if year and month:
        return f"{int(year):04d}-{int(month):02d}"
    if year:
        return str(year)
    return None


def _vector_image_url(vector: Optional[dict]) -> Optional[str]:
    """Assemble the highest-resolution URL from a VectorImage object."""
    if not vector:
        return None
    img = vector.get(_VECTOR_KEY) if _VECTOR_KEY in vector else vector
    if not isinstance(img, dict):
        return None
    root = img.get("rootUrl")
    artifacts = img.get("artifacts") or []
    if not root or not artifacts:
        return None
    largest = max(artifacts, key=lambda a: a.get("width", 0) or 0)
    segment = largest.get("fileIdentifyingUrlPathSegment", "")
    return f"{root}{segment}"


def _parse_experience(elements: list[dict]) -> list[Experience]:
    out: list[Experience] = []
    for el in elements or []:
        time_period = el.get("timePeriod") or {}
        start_raw = time_period.get("startDate")
        end_raw = time_period.get("endDate")
        company = el.get("company") or {}
        mini = company.get("miniCompany") or {}
        universal = mini.get("universalName")
        out.append(
            Experience(
                title=el.get("title"),
                company=el.get("companyName") or mini.get("name"),
                company_url=(
                    f"https://www.linkedin.com/company/{universal}/" if universal else None
                ),
                company_logo_url=_vector_image_url(mini.get("logo")),
                location=el.get("locationName"),
                start_date=_format_date(start_raw),
                end_date=_format_date(end_raw),
                is_current=bool(start_raw) and not end_raw,
                description=el.get("description"),
            )
        )
    return out


def _parse_education(elements: list[dict]) -> list[Education]:
    out: list[Education] = []
    for el in elements or []:
        time_period = el.get("timePeriod") or {}
        school = el.get("school") or {}
        out.append(
            Education(
                school=el.get("schoolName") or school.get("schoolName"),
                degree=el.get("degreeName"),
                field_of_study=el.get("fieldOfStudy"),
                start_date=_format_date(time_period.get("startDate")),
                end_date=_format_date(time_period.get("endDate")),
                description=el.get("description"),
                school_url=school.get("url"),
            )
        )
    return out


def _parse_certifications(elements: list[dict]) -> list[Certification]:
    out: list[Certification] = []
    for el in elements or []:
        time_period = el.get("timePeriod") or {}
        out.append(
            Certification(
                name=el.get("name"),
                authority=el.get("authority"),
                license_number=el.get("licenseNumber"),
                url=el.get("url"),
                start_date=_format_date(time_period.get("startDate")),
                end_date=_format_date(time_period.get("endDate")),
            )
        )
    return out


def _parse_languages(elements: list[dict]) -> list[Language]:
    out: list[Language] = []
    for el in elements or []:
        proficiency = el.get("proficiency")
        out.append(
            Language(
                name=el.get("name"),
                proficiency=_PROFICIENCY.get(proficiency, proficiency),
            )
        )
    return out


def _parse_skills(skills_json: Optional[dict]) -> list[str]:
    elements = (skills_json or {}).get("elements") or []
    return [e.get("name") for e in elements if e.get("name")]


def _text(value: Any) -> Any:
    """Unwrap AttributedText values used by normalized Voyager responses."""
    if isinstance(value, dict) and isinstance(value.get("text"), str):
        return value["text"]
    return value


def _normalise_dash_profile(response: dict[str, Any]) -> dict[str, Any]:
    """Convert `/identity/dash/profiles`' graph to the existing parser shape."""
    root = response.get("data") or {}
    refs = root.get("*elements") or root.get("elements") or []
    records = {
        item.get("entityUrn"): item
        for item in response.get("included", [])
        if isinstance(item, dict) and item.get("entityUrn")
    }
    profile = records.get(refs[0]) if refs else None
    if not profile:
        profile = next(
            (item for item in response.get("included", [])
             if isinstance(item, dict) and "Profile" in str(item.get("$type", ""))),
            {},
        )

    def resolve(ref: Any) -> dict[str, Any]:
        return records.get(ref, {}) if isinstance(ref, str) else {}

    def collection(ref: Any) -> list[dict[str, Any]]:
        collection_record = resolve(ref)
        values = collection_record.get("*elements") or collection_record.get("elements") or []
        return [resolve(value) for value in values]

    def first_value(*keys: str) -> Any:
        for key in keys:
            if key in profile and profile[key] is not None:
                value = profile[key]
                return resolve(value) if isinstance(value, str) else value
        return None

    positions: list[dict[str, Any]] = []
    for group in collection(profile.get("*profilePositionGroups")):
        for position in collection(group.get("*profilePositionInPositionGroup")):
            company = resolve(position.get("*company"))
            date_range = position.get("dateRange") or {}
            positions.append({
                "title": _text(position.get("title")),
                "companyName": _text(position.get("companyName")) or _text(company.get("name")),
                "company": {"miniCompany": {
                    "universalName": company.get("universalName"),
                    "name": _text(company.get("name")),
                    "logo": resolve(company.get("*logo")) or company.get("logo"),
                }},
                "locationName": _text(position.get("locationName")),
                "timePeriod": {"startDate": date_range.get("start"), "endDate": date_range.get("end")},
                "description": _text(position.get("description")),
            })

    educations = []
    for education in collection(profile.get("*profileEducations")):
        school = resolve(education.get("*school"))
        date_range = education.get("dateRange") or {}
        educations.append({
            "schoolName": _text(education.get("schoolName")) or _text(school.get("name")),
            "degreeName": _text(education.get("degreeName")),
            "fieldOfStudy": _text(education.get("fieldOfStudy")),
            "timePeriod": {"startDate": date_range.get("start"), "endDate": date_range.get("end")},
            "description": _text(education.get("description")),
            "school": {"url": school.get("url")},
        })

    certifications = []
    for item in collection(profile.get("*profileCertifications")):
        date_range = item.get("dateRange") or {}
        certifications.append({
            "name": _text(item.get("name")),
            "authority": _text(item.get("authority")),
            "licenseNumber": _text(item.get("licenseNumber")),
            "url": item.get("url"),
            "timePeriod": {"startDate": date_range.get("start"), "endDate": date_range.get("end")},
        })

    languages = []
    for item in collection(profile.get("*profileLanguages")):
        languages.append({"name": _text(item.get("name")), "proficiency": item.get("proficiency")})

    skills = []
    for item in collection(profile.get("*profileSkills")):
        name = _text(item.get("name"))
        if name:
            skills.append({"name": name})

    picture = first_value("profilePicture", "picture")
    background = first_value("backgroundImage", "backgroundImageUrl")

    geo = resolve((profile.get("geoLocation") or {}).get("geoUrn"))
    mini = {
        "firstName": _text(profile.get("firstName")),
        "lastName": _text(profile.get("lastName")),
        "publicIdentifier": profile.get("publicIdentifier"),
        "entityUrn": profile.get("entityUrn"),
        "picture": picture,
        "backgroundImage": background,
    }
    return {
        "profile": {
            "firstName": _text(profile.get("firstName")),
            "lastName": _text(profile.get("lastName")),
            "headline": _text(profile.get("headline")),
            "summary": _text(profile.get("summary")),
            "locationName": _text(profile.get("locationName")) or _text(geo.get("defaultLocalizedName")),
            "geoCountryName": _text(geo.get("defaultLocalizedName")),
            "industryName": _text(profile.get("industryName")),
            "miniProfile": mini,
        },
        "positionView": {"elements": positions},
        "educationView": {"elements": educations},
        "certificationView": {"elements": certifications},
        "languageView": {"elements": languages},
        "skillsView": {"elements": skills},
    }


def parse_profile(
    profile_view: dict[str, Any],
    skills_json: Optional[dict] = None,
) -> tuple[Profile, dict[str, Optional[str]]]:
    """Return (Profile, meta) where meta = {"urn_id": ..., "public_id": ...}."""
    data = profile_view or {}
    if "included" in data and "profile" not in data:
        data = _normalise_dash_profile(data)
    p = data.get("profile") or {}
    mini = p.get("miniProfile") or {}

    first = p.get("firstName") or mini.get("firstName")
    last = p.get("lastName") or mini.get("lastName")
    full = " ".join(part for part in (first, last) if part) or None

    basic_location = (p.get("location") or {}).get("basicLocation") or {}
    location = Location(
        name=p.get("locationName") or p.get("geoLocationName"),
        country=p.get("geoCountryName") or basic_location.get("countryCode"),
    )

    profile = Profile(
        first_name=first,
        last_name=last,
        full_name=full,
        headline=p.get("headline"),
        summary=p.get("summary"),
        location=location,
        industry=p.get("industryName"),
        profile_picture_url=_vector_image_url(mini.get("picture")),
        background_image_url=_vector_image_url(mini.get("backgroundImage")),
        experience=_parse_experience((data.get("positionView") or {}).get("elements") or []),
        education=_parse_education((data.get("educationView") or {}).get("elements") or []),
        skills=_parse_skills(skills_json) or _parse_skills(
            {"elements": (data.get("skillsView") or {}).get("elements") or []}
        ),
        certifications=_parse_certifications(
            (data.get("certificationView") or {}).get("elements") or []
        ),
        languages=_parse_languages((data.get("languageView") or {}).get("elements") or []),
    )

    meta = {
        "urn_id": _id_from_urn(mini.get("entityUrn")),
        "public_id": mini.get("publicIdentifier"),
    }
    return profile, meta
