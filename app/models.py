"""
Pydantic models for the ICP Scoring Engine.

These schemas validate the nested, multi-source JSON payloads that come in
from lead-gen tools (e.g. Clay, Apollo, scraped company pages, etc). Real
lead sources are messy and inconsistent, so we validate strictly on ingest
and normalize into a single canonical `Lead` shape before it ever touches
the scoring or LLM layers.
"""

from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Optional

from pydantic import BaseModel, Field, HttpUrl, field_validator


class CompanySize(str, Enum):
    micro = "1-10"
    small = "11-50"
    mid = "51-200"
    large = "201-1000"
    enterprise = "1000+"


class Contact(BaseModel):
    """A single point of contact at the target company."""

    full_name: str
    title: str
    email: Optional[str] = None
    linkedin_url: Optional[HttpUrl] = None
    seniority: Optional[str] = Field(
        default=None, description="e.g. 'C-Level', 'VP', 'Director', 'Manager', 'IC'"
    )


class Firmographics(BaseModel):
    """Structured company-level attributes used directly in scoring."""

    industry: str
    company_size: CompanySize
    estimated_arr_usd: Optional[float] = Field(
        default=None, ge=0, description="Estimated annual revenue in USD, if known"
    )
    country: str
    tech_stack: list[str] = Field(default_factory=list)
    funding_stage: Optional[str] = None

    @field_validator("industry", "country")
    @classmethod
    def _strip_and_titlecase(cls, v: str) -> str:
        return v.strip()


class RawLeadPayload(BaseModel):
    """
    The raw, nested shape a lead source hands us. Deliberately loose in a
    couple of places (e.g. `unstructured_notes`, `raw_scrape_text`) because
    that's exactly the messy free-text an LLM qualification step exists to
    make sense of.
    """

    source: str = Field(..., description="e.g. 'clay_export', 'manual_scrape', 'apollo'")
    ingested_at: datetime = Field(default_factory=datetime.utcnow)
    company_name: str
    domain: Optional[str] = None
    firmographics: Firmographics
    contacts: list[Contact] = Field(default_factory=list)
    raw_scrape_text: Optional[str] = Field(
        default=None,
        description="Unstructured text scraped from the company site / LinkedIn "
        "'about' section — this is what the LLM qualification step reads.",
    )
    scrape_url: Optional[HttpUrl] = Field(
        default=None,
        description="If raw_scrape_text isn't provided, the pipeline will fetch "
        "and extract text from this URL instead (see app/scraper.py).",
    )
    unstructured_notes: Optional[str] = None


class QualificationResult(BaseModel):
    """Output of the LLM-driven intent/context qualification step."""

    intent_signal: str = Field(
        ..., description="'high' | 'medium' | 'low' — inferred buying-intent signal"
    )
    summary: str = Field(..., description="1-2 sentence LLM-generated context summary")
    pain_points: list[str] = Field(default_factory=list)
    recommended_angle: str = Field(
        default="", description="Suggested outbound personalization angle"
    )
    model_used: str = "mock"


class ScoredLead(BaseModel):
    """Final canonical record: what gets written to the CRM."""

    company_name: str
    domain: Optional[str]
    icp_score: float = Field(..., ge=0, le=100)
    tier: str = Field(..., description="'A' | 'B' | 'C' | 'D'")
    firmographics: Firmographics
    qualification: QualificationResult
    top_contact: Optional[Contact] = None
    scored_at: datetime = Field(default_factory=datetime.utcnow)
