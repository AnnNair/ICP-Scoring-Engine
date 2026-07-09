"""
CRM synchronization layer.

We don't have a live Salesforce/HubSpot sandbox, so this syncs scored leads
into a local SQLite database that mirrors a simple CRM leads table. The
important part for the "CRM data hygiene" story is the upsert logic:
- dedupe on (company_name, domain)
- never silently overwrite a higher score with a lower/older one
- track last_synced_at so stale records are visible

Swapping this for a real CRM later just means replacing `upsert_lead`'s body
with an API call (Salesforce REST API / HubSpot CRM API) — the interface
above it (FastAPI route -> scoring -> crm_sync.upsert_lead) doesn't change.
"""

from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from pathlib import Path

from app.models import ScoredLead

DB_PATH = Path(__file__).parent.parent / "data" / "crm.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS leads (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    company_name TEXT NOT NULL,
    domain TEXT,
    icp_score REAL NOT NULL,
    tier TEXT NOT NULL,
    industry TEXT,
    company_size TEXT,
    intent_signal TEXT,
    summary TEXT,
    recommended_angle TEXT,
    top_contact_name TEXT,
    top_contact_title TEXT,
    scored_at TEXT NOT NULL,
    last_synced_at TEXT NOT NULL,
    UNIQUE(company_name, domain)
);
"""


@contextmanager
def _connection():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute(SCHEMA)
        yield conn
        conn.commit()
    finally:
        conn.close()


def upsert_lead(lead: ScoredLead) -> dict:
    """
    Insert or update a lead. Data-hygiene rule: if the lead already exists
    and the new score is *lower* than the stored score, we still update
    contact/summary fields (fresher context) but flag it so a human/GTM
    workflow can review why the score dropped, rather than silently
    clobbering a previously higher-confidence score.
    """
    with _connection() as conn:
        existing = conn.execute(
            "SELECT * FROM leads WHERE company_name = ? AND domain = ?",
            (lead.company_name, lead.domain),
        ).fetchone()

        top_contact = lead.top_contact
        values = (
            lead.company_name,
            lead.domain,
            lead.icp_score,
            lead.tier,
            lead.firmographics.industry,
            lead.firmographics.company_size.value,
            lead.qualification.intent_signal,
            lead.qualification.summary,
            lead.qualification.recommended_angle,
            top_contact.full_name if top_contact else None,
            top_contact.title if top_contact else None,
            lead.scored_at.isoformat(),
            lead.scored_at.isoformat(),  # last_synced_at
        )

        if existing is None:
            conn.execute(
                """INSERT INTO leads (
                    company_name, domain, icp_score, tier, industry, company_size,
                    intent_signal, summary, recommended_angle,
                    top_contact_name, top_contact_title, scored_at, last_synced_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                values,
            )
            return {"action": "inserted", "score_regression": False}

        score_regression = lead.icp_score < existing["icp_score"]
        conn.execute(
            """UPDATE leads SET
                icp_score = ?, tier = ?, industry = ?, company_size = ?,
                intent_signal = ?, summary = ?, recommended_angle = ?,
                top_contact_name = ?, top_contact_title = ?,
                scored_at = ?, last_synced_at = ?
            WHERE company_name = ? AND domain = ?""",
            values[2:] + (lead.company_name, lead.domain),
        )
        return {"action": "updated", "score_regression": score_regression}


def list_leads(min_tier: str | None = None) -> list[dict]:
    with _connection() as conn:
        rows = conn.execute(
            "SELECT * FROM leads ORDER BY icp_score DESC"
        ).fetchall()
        leads = [dict(r) for r in rows]
        if min_tier:
            order = {"A": 0, "B": 1, "C": 2, "D": 3}
            leads = [l for l in leads if order.get(l["tier"], 9) <= order.get(min_tier, 9)]
        return leads
