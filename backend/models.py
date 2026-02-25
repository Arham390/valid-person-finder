"""
models.py
---------
All Pydantic data models for the Valid Person Finder pipeline.
Single source of truth for data shapes used across every module.
"""

from __future__ import annotations

from enum import Enum
from typing import List, Optional

from pydantic import BaseModel, Field, HttpUrl, field_validator


# ---------------------------------------------------------------------------
# Enums
# ---------------------------------------------------------------------------

class SourceType(str, Enum):
    LINKEDIN   = "linkedin"
    COMPANY    = "company_website"
    WIKIPEDIA  = "wikipedia"
    CRUNCHBASE = "crunchbase"
    NEWS       = "news"
    UNKNOWN    = "unknown"


class SearchEngine(str, Enum):
    DUCKDUCKGO = "duckduckgo"
    BRAVE      = "brave"


# ---------------------------------------------------------------------------
# Input
# ---------------------------------------------------------------------------

class PersonQuery(BaseModel):
    """Input payload for the /find-person endpoint."""
    company:     str  = Field(..., min_length=1, description="Company name, e.g. 'Facebook'")
    designation: str  = Field(..., min_length=1, description="Job title or alias, e.g. 'CEO'")
    fetch_pages: bool = Field(True, description="Set false to skip live BeautifulSoup page fetch (faster, less likely to time out)")

    @field_validator("company", "designation", mode="before")
    @classmethod
    def strip_whitespace(cls, v: str) -> str:
        return v.strip()


# ---------------------------------------------------------------------------
# Intermediate: a candidate name extracted from a single result
# ---------------------------------------------------------------------------

class NameCandidate(BaseModel):
    """A person name candidate extracted from one search result."""
    first_name:  str
    last_name:   str
    raw_text:    str             # snippet / heading the name was pulled from
    source_url:  str
    source_type: SourceType = SourceType.UNKNOWN
    engine:      SearchEngine

    @property
    def full_name(self) -> str:
        return f"{self.first_name} {self.last_name}"


# ---------------------------------------------------------------------------
# Pipeline state (passed between agents)
# ---------------------------------------------------------------------------

class PipelineState(BaseModel):
    """Mutable state flowing through Researcher → Validator → Reporter agents."""
    query:          PersonQuery
    queries_used:   List[str]            = Field(default_factory=list)
    raw_snippets:   List[dict]           = Field(default_factory=list)   # raw SearchResult dicts
    candidates:     List[NameCandidate]  = Field(default_factory=list)
    validated_name: Optional[NameCandidate] = None
    attempts:       int                  = 0
    agent_log:      List[str]            = Field(default_factory=list)

    def log(self, msg: str) -> None:
        self.agent_log.append(msg)


# ---------------------------------------------------------------------------
# Output
# ---------------------------------------------------------------------------

class PersonResult(BaseModel):
    """Final structured output returned by the API."""
    first_name:  str
    last_name:   str
    full_name:   str
    title:       str
    source_url:  str
    source_type: SourceType
    confidence:  float = Field(..., ge=0.0, le=1.0)
    all_sources: List[str] = Field(default_factory=list)
    agent_log:   List[str] = Field(default_factory=list)


class NotFoundResult(BaseModel):
    """Returned when no person could be identified."""
    company:     str
    designation: str
    message:     str = "No person found for the given company and designation."
    queries_tried: List[str] = Field(default_factory=list)
    agent_log:   List[str]   = Field(default_factory=list)


class APIResponse(BaseModel):
    """Top-level API envelope."""
    success: bool
    data:    Optional[PersonResult]    = None
    error:   Optional[NotFoundResult]  = None
