from types import SimpleNamespace

import pytest

from app.api.insights import InsightResponse
from app.services.analytics import AnalyticalFinding, AnalyticsResult
from app.services.insight_evidence import ProcessedInsights, process_profile_insights


def _profile(
    *,
    trust="strong",
    consistency="holds in both halves",
    correlation=0.64,
    difference=1.25,
    q_value=0.03,
    estimate=True,
    factor="outside",
    trust_text="",
):
    finding = AnalyticalFinding.model_validate({
        "factor": factor,
        "outcome": "mood",
        "lag_days": 1,
        "evidence": {
            "method": "pearson_correlation",
            "sample_size": 24,
            "estimate": {"name": "r", "value": correlation} if estimate else None,
        },
    })
    stats = SimpleNamespace(
        days=24,
        correlation=correlation,
        avg_difference=difference,
        hold_rate=0.75,
        baseline_rate=0.42,
        shuffle_p=0.006,
        q_value=q_value,
        consistency=consistency,
    )
    pattern = SimpleNamespace(
        trust=trust, trust_text=trust_text, stats=stats,
        chart=SimpleNamespace(threshold=30, comparison_group_sample_size=None),
        to_finding=lambda: finding,
    )
    result = AnalyticsResult(user_id="U06", source="engine", findings=[finding])
    return SimpleNamespace(patterns=[pattern], to_analytics_result=lambda: result)


def test_strong_result_preserves_evidence_and_frontend_shape() -> None:
    profile = _profile()
    first = process_profile_insights("U06", profile)
    insight = first.insights[0]
    assert first.data_sufficiency == "sufficient"
    assert insight.data_sufficiency == "sufficient"
    assert insight.confidence.level == "high"
    assert insight.confidence.engine_label == "strong"
    assert insight.confidence.explanation in insight.evidence_text
    assert insight.evidence.model_dump() == {
        "method": "pearson_correlation", "sample_size": 24,
        "estimate": {"name": "r", "value": 0.64, "unit": None},
        "factor": "outside", "outcome": "mood", "lag_days": 1,
        "direction": "positive", "paired_observations": 24, "correlation": 0.64,
        "average_difference": 1.25, "pattern_frequency": 0.75, "baseline_frequency": 0.42,
        "shuffle_p_value": 0.006, "adjusted_q_value": 0.03,
        "consistency": "holds in both halves", "comparison_threshold": 30,
        "comparison_group_sample_size": None,
        "analysis_start": None, "analysis_end": None, "missing_observations": None,
        "data_coverage": None,
    }
    assert "75%" in insight.evidence_text and "42%" in insight.evidence_text
    assert "across all paired observations" in insight.evidence_text
    assert "does not establish cause" in insight.evidence_text
    assert "1 calendar day later" in insight.summary
    assert "unlikely to be chance" not in insight.evidence_text
    assert InsightResponse.model_validate(insight.to_card()).model_dump() == insight.to_card()
    assert ProcessedInsights.model_validate_json(first.model_dump_json()) == first
    assert process_profile_insights("U06", profile) == first


def test_early_hint_preserves_negative_association_and_limitations() -> None:
    profile = _profile(
        trust="early hint", correlation=-0.14, difference=-0.45,
        consistency="not enough to split", factor="temp",
        trust_text="This may just reflect the heat wave or cold snap.",
    )
    insight = process_profile_insights("U06", profile).insights[0]

    assert insight.confidence.level == "moderate"
    assert insight.confidence.engine_label == "early hint"
    assert insight.evidence.correlation == -0.14
    assert insight.evidence.direction == "negative"
    assert "lower values of the other" in insight.summary
    assert any("two periods" in item for item in insight.limitations)
    assert any("regional weather" in item for item in insight.limitations)
    assert any("cold-snap weeks" in item for item in insight.limitations)


@pytest.mark.parametrize(
    "options",
    [
        {"trust": "weak"},
        {"trust": "not shown"},
        {"consistency": "only in one half"},
        {"consistency": "not enough to split"},
        {"difference": -1.25},
        {"estimate": False},
        {"q_value": float("nan")},
        {"q_value": float("inf")},
        {"q_value": 1.5},
    ],
)
def test_unsupported_or_conflicting_evidence_does_not_produce_cards(options) -> None:
    result = process_profile_insights("U06", _profile(**options))

    assert result.data_sufficiency == "insufficient_evidence"
    assert result.insights == []
    assert "withheld" in result.limitations[0]


@pytest.mark.parametrize("reason", ["No paired observations.", "The engine did not publish a pattern."])
def test_empty_results_keep_the_reported_reason(reason: str) -> None:
    analytics = AnalyticsResult(user_id="U06", source="engine", findings=[], limitations=[reason])
    profile = SimpleNamespace(patterns=[], to_analytics_result=lambda: analytics)
    result = process_profile_insights("U06", profile)

    assert result.data_sufficiency == "insufficient_evidence"
    assert result.insights == []
    assert result.limitations == [reason]


def test_separate_profiles_and_misaligned_evidence_cannot_be_combined() -> None:
    profile = _profile()
    with pytest.raises(ValueError, match="different profile"):
        process_profile_insights("U07", profile)

    profile.patterns = _profile(factor="sleep_h").patterns
    assert process_profile_insights("U06", profile).insights == []
