# AI-Powered ICP Scoring Engine & CRM Synchronizer

A programmatic data pipeline that ingests multi-source business leads from
nested JSON payloads (validated via Pydantic), runs them through an LLM for
automated intent-analysis and context qualification, computes an ICP
(Ideal Customer Profile) fit score via a weighted scoring matrix, and syncs
qualified leads into a CRM store — with data-hygiene safeguards against
silent score regressions.

Built for a lead-enrichment / GTM-automation use case: think "before this
lead ever reaches a human SDR, it's already scored, summarized, and tagged
with a suggested outbound angle."

## Architecture

```
Raw JSON lead payload
        │  (FastAPI POST /leads/ingest)
        ▼
Pydantic validation (models.py)  ──► rejects malformed/incomplete payloads
        │
        ▼
LLM qualification (llm_qualifier.py) ──► intent signal, pain points,
        │                                 recommended outbound angle
        ▼
ICP scoring matrix (scoring.py)  ──► 0-100 score, A/B/C/D tier
        │
        ▼
CRM sync (crm_sync.py) ──► upsert into SQLite "CRM", dedupe + score-
        │                    regression flagging
        ▼
GET /leads  ──► query synced, scored leads
```

## Why these design choices

- **FastAPI + Pydantic**: strict schema validation on ingest is the actual
  "CRM data hygiene" story — garbage lead payloads get rejected with a
  clear 422 before they ever reach scoring, instead of silently corrupting
  the CRM.
- **Pluggable LLM provider (Groq, free tier)**: `llm_qualifier.py` calls
  Groq's OpenAI-compatible chat completions endpoint. If no API key is
  configured, it falls back to a deterministic keyword-based qualifier, so
  the whole pipeline is runnable and demoable with zero setup.
- **Transparent scoring matrix, not a black box**: the ICP score is a
  hand-tunable weighted sum (company size, industry fit, tech stack
  signals, funding stage, LLM-inferred intent). In a real GTM org, RevOps
  needs to be able to read and adjust these weights in minutes — not
  retrain a model.
- **Mock CRM via SQLite**: no real Salesforce/HubSpot sandbox was
  available, so leads sync into a local SQLite table with the same
  upsert/dedupe logic a real CRM integration would need. Swapping in a
  real CRM API later only touches `crm_sync.py` — the pipeline above it
  doesn't change.

## Setup

```bash
cd icp-scoring-engine
python -m venv venv && source venv/bin/activate   # optional but recommended
pip install -r requirements.txt
```

### Getting a free LLM API key (optional but recommended)

The project runs out of the box in **mock mode** (no key needed). To use
a real LLM for qualification:

1. Go to [console.groq.com](https://console.groq.com) and sign up (free).
2. Create an API key under **API Keys**.
3. Set it as an environment variable:
   ```bash
   export GROQ_API_KEY="your-key-here"
   ```
4. (Optional) Override the model — defaults to `llama-3.1-8b-instant`:
   ```bash
   export GROQ_MODEL="llama-3.1-70b-versatile"
   ```

Without a key set, `qualify_lead()` automatically falls back to a
keyword-based mock qualifier — the API, scoring, and CRM sync all still
work identically.

## Running it

```bash
uvicorn app.main:app --reload
```

Visit **http://127.0.0.1:8000/docs** for interactive Swagger UI.

Visit **http://127.0.0.1:8000/dashboard/** for a simple visual dashboard —
a leads table with score bars, tier badges, and a form to scrape-and-score
a new lead from a live URL, without needing curl at all.

### Quick demo

```bash
# Load the 5 synthetic sample leads through the full pipeline
curl -X POST http://127.0.0.1:8000/leads/load-sample

# See all scored/synced leads, sorted by ICP score
curl http://127.0.0.1:8000/leads

# Filter to only Tier A/B leads
curl "http://127.0.0.1:8000/leads?min_tier=B"

# Ingest a single custom lead (raw_scrape_text already provided)
curl -X POST http://127.0.0.1:8000/leads/ingest \
  -H "Content-Type: application/json" \
  -d @data/sample_leads.json  # (use a single object, not the array, for this endpoint)

# Ingest a lead by scraping a live URL instead of providing text yourself
curl -X POST http://127.0.0.1:8000/leads/scrape-and-ingest \
  -H "Content-Type: application/json" \
  -d '{
    "source": "manual_scrape",
    "company_name": "Example Co",
    "domain": "example.com",
    "firmographics": {
      "industry": "saas",
      "company_size": "51-200",
      "country": "India",
      "tech_stack": ["AWS"]
    },
    "contacts": [],
    "scrape_url": "https://example.com/about"
  }'
```

### Web scraping (`/leads/scrape-and-ingest`)

If a lead payload has no `raw_scrape_text`, provide a `scrape_url` instead —
`app/scraper.py` fetches the page with `httpx`, strips scripts/nav/footer
noise with BeautifulSoup, and truncates to ~3000 characters before handing
it to the LLM qualifier. Fetch failures (bad domain, timeout, 4xx/5xx)
return a clean `502` rather than silently proceeding with empty text.

## Running tests

```bash
python -m pytest tests/ -v
```

8 unit tests cover the scoring matrix (tier boundaries, capping, industry
weighting) and the mock LLM qualifier (intent keyword detection, pain-point
extraction, no-data handling).

## Project structure

```
icp-scoring-engine/
├── app/
│   ├── main.py           # FastAPI routes
│   ├── models.py         # Pydantic schemas (RawLeadPayload, ScoredLead, etc.)
│   ├── scoring.py         # ICP weighted scoring matrix
│   ├── llm_qualifier.py   # LLM (Groq) intent qualification + mock fallback
│   ├── crm_sync.py        # SQLite-backed mock CRM upsert/query layer
│   ├── scraper.py         # httpx + BeautifulSoup live URL text extraction
│   └── static/
│       └── index.html     # Simple dashboard: leads table + scrape form
├── data/
│   └── sample_leads.json  # 5 synthetic realistic company leads
├── tests/
│   ├── test_scoring.py
│   ├── test_llm_qualifier.py
│   └── test_scraper.py
└── requirements.txt
```

## Possible extensions

- Swap SQLite for a real Salesforce/HubSpot API call in `crm_sync.py`.
- Add a `/leads/scrape` endpoint that pulls `raw_scrape_text` from a real
  company URL instead of requiring it in the payload.
- Add outbound copy *generation* (not just a recommended angle) as a
  second LLM call, gated behind a human-approval step before sending.
