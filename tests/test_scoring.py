from app.models import CompanySize, Firmographics, QualificationResult
from app.scoring import compute_icp_score, tier_for_score


def make_firmo(**overrides):
    defaults = dict(
        industry="fintech",
        company_size=CompanySize.mid,
        country="India",
        tech_stack=["Stripe", "AWS"],
        funding_stage="series b",
    )
    defaults.update(overrides)
    return Firmographics(**defaults)


def make_qual(intent="high"):
    return QualificationResult(
        intent_signal=intent,
        summary="test",
        pain_points=["test"],
        recommended_angle="test",
    )


def test_high_fit_lead_scores_tier_a():
    firmo = make_firmo()
    qual = make_qual("high")
    score, tier = compute_icp_score(firmo, qual)
    assert score >= 75
    assert tier == "A"


def test_low_fit_lead_scores_low_tier():
    firmo = make_firmo(
        industry="logistics",
        company_size=CompanySize.micro,
        tech_stack=[],
        funding_stage=None,
    )
    qual = make_qual("low")
    score, tier = compute_icp_score(firmo, qual)
    assert score < 35
    assert tier == "D"


def test_score_is_capped_at_100():
    firmo = make_firmo(
        tech_stack=["stripe", "shopify", "salesforce", "hubspot", "razorpay", "aws"]
    )
    qual = make_qual("high")
    score, _ = compute_icp_score(firmo, qual)
    assert score <= 100


def test_tier_boundaries():
    assert tier_for_score(75) == "A"
    assert tier_for_score(74.9) == "B"
    assert tier_for_score(55) == "B"
    assert tier_for_score(54.9) == "C"
    assert tier_for_score(35) == "C"
    assert tier_for_score(34.9) == "D"


def test_medium_industry_scores_lower_than_high_fit():
    qual = make_qual("medium")
    high_fit = make_firmo(industry="fintech")
    med_fit = make_firmo(industry="healthcare")
    high_score, _ = compute_icp_score(high_fit, qual)
    med_score, _ = compute_icp_score(med_fit, qual)
    assert high_score > med_score
