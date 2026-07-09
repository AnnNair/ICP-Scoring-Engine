"""
AI-Powered ICP Scoring Engine & CRM Synchronizer
--------------------------------------------------
Entry point: FastAPI app exposing endpoints to ingest raw lead payloads,
run them through LLM-based qualification + ICP scoring, and sync the
result into a (mock) CRM.

Run locally:
    uvicorn app.main:app --reload

Then visit http://127.0.0.1:8000/docs for interactive Swagger UI.
"""

from __future__ import annotations

import json
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.staticfiles import StaticFiles
from pydantic import ValidationError

from app.crm_sync import list_leads, upsert_lead
from app.llm_qualifier import qualify_lead
from app.models import RawLeadPayload, ScoredLead
from app.scoring import compute_icp_score, tier_for_score
from app.scraper import ScrapeError, fetch_and_extract_text

app = FastAPI(
    title="AI-Powered ICP Scoring Engine & CRM Synchronizer",
    description=(
        "Ingests multi-source lead payloads, runs LLM-driven intent "
        "qualification, computes an ICP fit score, and syncs results "
        "into a CRM store."
    ),
    version="1.0.0",
)

SAMPLE_DATA_PATH = Path(__file__).parent.parent / "data" / "sample_leads.json"
STATIC_DIR = Path(__file__).parent / "static"

app.mount("/dashboard", StaticFiles(directory=STATIC_DIR, html=True), name="dashboard")


def _process_lead(raw: RawLeadPayload) -> ScoredLead:
    qualification = qualify_lead(raw.raw_scrape_text, raw.company_name)
    score, tier = compute_icp_score(raw.firmographics, qualification)

    top_contact = None
    if raw.contacts:
        seniority_rank = {"C-Level": 0, "VP": 1, "Director": 2, "Manager": 3, "IC": 4}
        top_contact = sorted(
            raw.contacts, key=lambda c: seniority_rank.get(c.seniority or "IC", 9)
        )[0]

    return ScoredLead(
        company_name=raw.company_name,
        domain=raw.domain,
        icp_score=score,
        tier=tier,
        firmographics=raw.firmographics,
        qualification=qualification,
        top_contact=top_contact,
    )


@app.post("/leads/ingest", response_model=ScoredLead)
def ingest_lead(payload: RawLeadPayload):
    """
    Ingest a single raw lead payload (nested JSON), run LLM qualification +
    ICP scoring, and upsert into the CRM store.
    """
    try:
        scored = _process_lead(payload)
    except Exception as exc:
        raise HTTPException(status_code=422, detail=f"Failed to process lead: {exc}")

    sync_result = upsert_lead(scored)
    return {**scored.model_dump(), "_sync": sync_result}


@app.post("/leads/scrape-and-ingest", response_model=ScoredLead)
def scrape_and_ingest(payload: RawLeadPayload):
    """
    Same as /leads/ingest, except if `raw_scrape_text` is omitted and
    `scrape_url` is provided instead, this fetches and extracts text from
    that live URL before running LLM qualification + scoring. This is the
    "real scraping" entry point for leads sourced as a bare domain rather
    than pre-scraped text (e.g. straight from a Clay/Apollo export).
    """
    if not payload.raw_scrape_text:
        if not payload.scrape_url:
            raise HTTPException(
                status_code=400,
                detail="Provide either raw_scrape_text or scrape_url.",
            )
        try:
            payload.raw_scrape_text = fetch_and_extract_text(str(payload.scrape_url))
        except ScrapeError as exc:
            raise HTTPException(status_code=502, detail=str(exc))

    try:
        scored = _process_lead(payload)
    except Exception as exc:
        raise HTTPException(status_code=422, detail=f"Failed to process lead: {exc}")

    sync_result = upsert_lead(scored)
    return {**scored.model_dump(), "_sync": sync_result}


@app.post("/leads/ingest-batch")
def ingest_batch(payloads: list[RawLeadPayload]):
    """Bulk ingest — mirrors how a real Clay/Zapier export would arrive."""
    results = []
    errors = []
    for i, raw in enumerate(payloads):
        try:
            scored = _process_lead(raw)
            sync_result = upsert_lead(scored)
            results.append({"index": i, "company": scored.company_name,
                             "score": scored.icp_score, "tier": scored.tier,
                             "sync": sync_result})
        except Exception as exc:
            errors.append({"index": i, "error": str(exc)})
    return {"processed": len(results), "failed": len(errors),
            "results": results, "errors": errors}


@app.post("/leads/load-sample")
def load_sample():
    """Convenience endpoint: loads data/sample_leads.json and ingests it all."""
    raw_json = json.loads(SAMPLE_DATA_PATH.read_text())
    payloads = []
    for item in raw_json:
        try:
            payloads.append(RawLeadPayload(**item))
        except ValidationError as exc:
            raise HTTPException(status_code=422, detail=str(exc))
    return ingest_batch(payloads)


@app.get("/leads")
def get_leads(min_tier: str | None = None):
    """List all leads currently in the CRM store, optionally filtered by tier."""
    return list_leads(min_tier=min_tier)


@app.get("/health")
def health():
    return {"status": "ok"}
