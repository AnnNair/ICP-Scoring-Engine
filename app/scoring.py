"""
ICP (Ideal Customer Profile) scoring matrix.

Takes validated firmographic + qualification data and produces a 0-100
score plus a tier (A/B/C/D). The weights below encode a fairly typical
B2B SaaS/fintech ICP: mid-market+ companies, certain high-fit industries,
and strong LLM-inferred intent all push the score up.

This is intentionally a transparent, hand-tunable weighted matrix rather
than a black-box model — in a real GTM org this is the kind of thing RevOps
wants to be able to read and adjust in five minutes, not retrain.
"""

from __future__ import annotations

from app.models import CompanySize, Firmographics, QualificationResult

# --- Tunable weights -------------------------------------------------------

COMPANY_SIZE_SCORE = {
    CompanySize.micro: 5,
    CompanySize.small: 15,
    CompanySize.mid: 30,
    CompanySize.large: 25,
    CompanySize.enterprise: 20,
}

# Higher-fit industries for a fintech/payments-style ICP.
HIGH_FIT_INDUSTRIES = {
    "fintech", "payments", "e-commerce", "saas", "banking",
    "financial services", "retail", "marketplace",
}
MEDIUM_FIT_INDUSTRIES = {"healthcare", "logistics", "edtech", "insurance"}

INTENT_SCORE = {"high": 30, "medium": 15, "low": 0}

TECH_STACK_BONUS_PER_MATCH = 3
RELEVANT_TECH_SIGNALS = {"stripe", "shopify", "salesforce", "hubspot", "razorpay", "aws"}

FUNDING_STAGE_SCORE = {
    "seed": 5, "series a": 10, "series b": 15,
    "series c": 12, "growth": 10, "public": 8,
}


def score_industry(industry: str) -> float:
    normalized = industry.strip().lower()
    if normalized in HIGH_FIT_INDUSTRIES:
        return 20
    if normalized in MEDIUM_FIT_INDUSTRIES:
        return 10
    return 3


def score_tech_stack(tech_stack: list[str]) -> float:
    matches = sum(1 for t in tech_stack if t.strip().lower() in RELEVANT_TECH_SIGNALS)
    return min(matches * TECH_STACK_BONUS_PER_MATCH, 12)  # capped bonus


def score_funding(stage: str | None) -> float:
    if not stage:
        return 0
    return FUNDING_STAGE_SCORE.get(stage.strip().lower(), 3)


def tier_for_score(score: float) -> str:
    if score >= 75:
        return "A"
    if score >= 55:
        return "B"
    if score >= 35:
        return "C"
    return "D"


def compute_icp_score(
    firmo: Firmographics, qualification: QualificationResult
) -> tuple[float, str]:
    """Returns (score 0-100, tier 'A'-'D')."""
    size_pts = COMPANY_SIZE_SCORE.get(firmo.company_size, 0)
    industry_pts = score_industry(firmo.industry)
    tech_pts = score_tech_stack(firmo.tech_stack)
    funding_pts = score_funding(firmo.funding_stage)
    intent_pts = INTENT_SCORE.get(qualification.intent_signal.lower(), 0)

    raw_total = size_pts + industry_pts + tech_pts + funding_pts + intent_pts
    score = round(min(raw_total, 100), 1)
    return score, tier_for_score(score)
