"""Pydantic models describing the API's response shape.

The schema is intentionally *nested* (arrays for experience/education/skills/
certifications/languages), which goes beyond the Phantombuster reference
(which flattens experience & education to the two most recent and omits
certifications and languages entirely).

Every field is optional and defaults to null / empty so partial or private
profiles degrade gracefully rather than erroring ("...when available").
"""
from __future__ import annotations

from typing import Optional

from pydantic import BaseModel, Field


class Location(BaseModel):
    name: Optional[str] = None
    country: Optional[str] = None


class Experience(BaseModel):
    title: Optional[str] = None
    company: Optional[str] = None
    company_url: Optional[str] = None
    company_logo_url: Optional[str] = None
    location: Optional[str] = None
    start_date: Optional[str] = None  # "YYYY" or "YYYY-MM"
    end_date: Optional[str] = None    # null when current
    is_current: bool = False
    description: Optional[str] = None


class Education(BaseModel):
    school: Optional[str] = None
    degree: Optional[str] = None
    field_of_study: Optional[str] = None
    start_date: Optional[str] = None
    end_date: Optional[str] = None
    description: Optional[str] = None
    school_url: Optional[str] = None


class Certification(BaseModel):
    name: Optional[str] = None
    authority: Optional[str] = None
    license_number: Optional[str] = None
    url: Optional[str] = None
    start_date: Optional[str] = None
    end_date: Optional[str] = None


class Language(BaseModel):
    name: Optional[str] = None
    proficiency: Optional[str] = None


class Profile(BaseModel):
    first_name: Optional[str] = None
    last_name: Optional[str] = None
    full_name: Optional[str] = None
    headline: Optional[str] = None
    summary: Optional[str] = None  # the "About" section
    location: Location = Field(default_factory=Location)
    industry: Optional[str] = None
    profile_picture_url: Optional[str] = None
    background_image_url: Optional[str] = None
    experience: list[Experience] = Field(default_factory=list)
    education: list[Education] = Field(default_factory=list)
    skills: list[str] = Field(default_factory=list)
    certifications: list[Certification] = Field(default_factory=list)
    languages: list[Language] = Field(default_factory=list)


class ProfileResponse(BaseModel):
    input_url: Optional[str] = None
    public_id: Optional[str] = None
    urn_id: Optional[str] = None
    fetched_at: str
    profile: Profile


class ErrorResponse(BaseModel):
    detail: str
