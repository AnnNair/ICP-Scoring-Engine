"""
LLM-driven intent analysis / context qualification.

Runs unstructured scraped text (company "about" pages, LinkedIn blurbs, etc.)
through an LLM to infer buying-intent signal, pain points, and a suggested
outbound personalization angle.

Provider: Groq (https://console.groq.com) — chosen because it has a genuinely
free tier and an OpenAI-compatible chat completions endpoint, so no paid key
is required to run this end-to-end. Swap GROQ_MODEL / the base URL if you'd
rather point this at OpenAI, Gemini, or Anthropic's API later.

If no GROQ_API_KEY is set, falls back to a deterministic mock qualifier so
the rest of the pipeline (scoring, CRM sync, API) is fully runnable/demoable
without any API key at all.
"""

from __future__ import annotations

import json
import os
import re

import httpx

from app.models import QualificationResult

GROQ_API_KEY = os.getenv("GROQ_API_KEY", "").strip()
GROQ_MODEL = os.getenv("GROQ_MODEL", "llama-3.1-8b-instant")
GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"

SYSTEM_PROMPT = """You are a B2B sales intelligence analyst. Given raw, \
unstructured scraped text about a company, infer their likely buying intent \
for a payments / fintech infrastructure product.

Respond ONLY with valid JSON matching exactly this shape, no prose, no \
markdown fences:
{
  "intent_signal": "high" | "medium" | "low",
  "summary": "1-2 sentence summary of the company's situation",
  "pain_points": ["short phrase", "short phrase"],
  "recommended_angle": "one sentence suggested outbound personalization angle"
}"""


def _mock_qualify(raw_text: str, company_name: str) -> QualificationResult:
    """Deterministic, keyword-based fallback — no network/API key needed."""
    text = (raw_text or "").lower()

    intent_keywords_high = ["hiring", "expanding", "raised", "funding", "launch", "scaling"]
    intent_keywords_med = ["growing", "new market", "partnership"]

    if any(k in text for k in intent_keywords_high):
        intent = "high"
    elif any(k in text for k in intent_keywords_med):
        intent = "medium"
    else:
        intent = "low"

    pain_points = []
    if "manual" in text or "spreadsheet" in text:
        pain_points.append("manual/spreadsheet-based operations")
    if "checkout" in text or "payment" in text:
        pain_points.append("payments/checkout friction")
    if not pain_points:
        pain_points.append("undetermined from available text")

    return QualificationResult(
        intent_signal=intent,
        summary=f"{company_name} shows {intent} intent based on available scrape text "
        f"(mock qualifier — no LLM key configured).",
        pain_points=pain_points,
        recommended_angle=f"Reference {company_name}'s growth trajectory and tie the "
        "outreach to reducing operational overhead.",
        model_used="mock-keyword-fallback",
    )


def _parse_llm_json(content: str) -> dict:
    """LLMs sometimes wrap JSON in fences or add stray text — extract robustly."""
    content = content.strip()
    content = re.sub(r"^```(json)?", "", content).strip()
    content = re.sub(r"```$", "", content).strip()
    match = re.search(r"\{.*\}", content, re.DOTALL)
    if not match:
        raise ValueError(f"Could not locate JSON object in LLM response: {content!r}")
    return json.loads(match.group(0))


def qualify_lead(raw_text: str | None, company_name: str) -> QualificationResult:
    """
    Main entry point. Calls Groq's free-tier API if GROQ_API_KEY is set;
    otherwise falls back to the mock qualifier.
    """
    if not raw_text or not raw_text.strip():
        return QualificationResult(
            intent_signal="low",
            summary=f"No scrape text available for {company_name}.",
            pain_points=["insufficient data"],
            recommended_angle="Gather more firmographic/context data before outreach.",
            model_used="none",
        )

    if not GROQ_API_KEY:
        return _mock_qualify(raw_text, company_name)

    payload = {
        "model": GROQ_MODEL,
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {
                "role": "user",
                "content": f"Company: {company_name}\n\nRaw scraped text:\n{raw_text}",
            },
        ],
        "temperature": 0.3,
        "max_tokens": 400,
    }
    headers = {"Authorization": f"Bearer {GROQ_API_KEY}", "Content-Type": "application/json"}

    try:
        resp = httpx.post(GROQ_URL, json=payload, headers=headers, timeout=20.0)
        resp.raise_for_status()
        content = resp.json()["choices"][0]["message"]["content"]
        parsed = _parse_llm_json(content)
        return QualificationResult(
            intent_signal=parsed.get("intent_signal", "low"),
            summary=parsed.get("summary", ""),
            pain_points=parsed.get("pain_points", []),
            recommended_angle=parsed.get("recommended_angle", ""),
            model_used=GROQ_MODEL,
        )
    except Exception as exc:  # network error, bad key, parse failure, etc.
        fallback = _mock_qualify(raw_text, company_name)
        fallback.summary += f" [LLM call failed, used fallback: {exc}]"
        return fallback
