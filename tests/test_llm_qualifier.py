from app.llm_qualifier import qualify_lead


def test_no_text_returns_low_intent():
    result = qualify_lead(None, "Acme Corp")
    assert result.intent_signal == "low"
    assert result.model_used == "none"


def test_hiring_keyword_triggers_high_intent_mock():
    text = "We are hiring aggressively and just closed our Series B funding round."
    result = qualify_lead(text, "Acme Corp")
    assert result.intent_signal == "high"
    assert "Acme Corp" in result.summary


def test_manual_process_flagged_as_pain_point():
    text = "Our team still relies on manual spreadsheets for reconciliation."
    result = qualify_lead(text, "Acme Corp")
    assert any("manual" in p.lower() for p in result.pain_points)
