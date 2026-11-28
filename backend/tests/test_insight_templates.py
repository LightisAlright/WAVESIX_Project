import json
from pathlib import Path

import pytest

from app.api.insights import InsightResponse
from app.services.analytics import AnalyticsResult
from app.services.insight_templates import render_insight_cards

FIXTURES = Path(__file__).with_name("fixtures")


def _result_fixture(name: str) -> AnalyticsResult:
    payload = json.loads((FIXTURES / f"{name}.json").read_text(encoding="utf-8"))
    return AnalyticsResult.model_validate(payload["result"])


def test_mock_finding_renders_a_deterministic_frontend_card() -> None:
    result = _result_fixture("analytics_with_finding")
    original = result.model_dump()

    cards = render_insight_cards(result.user_id, result)

    assert cards == render_insight_cards(result.user_id, result)
    assert result.model_dump() == original
    assert cards == [{
        "title": "Synthetic example: outdoor minutes and mood",
        "summary": "The finding compares outdoor minutes with mood measured on the same calendar day.",
        "evidence": (
            "Synthetic data for demonstration. Reported method: pearson correlation. "
            "Reported sample size: 3. Reported estimate: r = 1.0. "
            "This finding does not establish cause."
        ),
    }]
    assert InsightResponse.model_validate(cards[0]).model_dump() == cards[0]


def test_empty_result_produces_no_card() -> None:
    result = _result_fixture("analytics_no_findings")

    assert render_insight_cards(result.user_id, result) == []


def test_result_for_another_profile_is_rejected() -> None:
    result = _result_fixture("analytics_with_finding")

    with pytest.raises(ValueError, match="different profile"):
        render_insight_cards("U99", result)


def test_multiple_findings_preserve_order_missing_evidence_and_zero() -> None:
    result = AnalyticsResult.model_validate({
        "user_id": "U06",
        "source": "engine",
        "findings": [
            {
                "factor": "sleep_duration",
                "outcome": "mood",
                "lag_days": 2,
                "evidence": {"method": "pearson_correlation"},
            },
            {
                "factor": "outdoor_minutes",
                "outcome": "energy",
                "lag_days": 1,
                "evidence": {
                    "method": "mean_difference",
                    "sample_size": 12,
                    "estimate": {"name": "difference", "value": 0.0, "unit": "points"},
                },
            },
        ],
    })

    first, second = render_insight_cards("U06", result)

    assert first["title"] == "Sleep duration and mood"
    assert "2 calendar days later" in first["summary"]
    assert "did not report a sample size" in first["evidence"]
    assert "did not report an estimate" in first["evidence"]
    assert second["title"] == "Outdoor minutes and energy"
    assert "1 calendar day later" in second["summary"]
    assert "Reported sample size: 12." in second["evidence"]
    assert "difference = 0.0 points" in second["evidence"]
