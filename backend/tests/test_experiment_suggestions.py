from pathlib import Path

import pytest

from app.api.experiments import StartExperiment
from app.services.chart_data import attach_insight_charts
from app.services.engine_report import EngineReport
from app.services.experiment_suggestions import ExperimentSuggestions, suggest_experiments
from app.services.insight_evidence import (
    InsightConfidence,
    ProcessedInsight,
    ProcessedInsights,
    process_profile_insights,
)

REPORT = Path(__file__).resolve().parents[2] / "wavesix_insights.json"
MOCK = Path(__file__).with_name("fixtures") / "experiment_suggestions.json"


@pytest.fixture(scope="module")
def report() -> EngineReport:
    return EngineReport.from_json_file(REPORT)


@pytest.fixture
def example(report: EngineReport) -> ProcessedInsight:
    profile = next(profile for profile in report.users if profile.patterns)
    return process_profile_insights(profile.user_id, profile).insights[0]


def _insight(example, key, factor, outcome="mood", lag=0, level="high", **extra):
    evidence = example.evidence.model_dump()
    evidence.update(factor=factor, outcome=outcome, lag_days=lag, **extra)
    confidence = InsightConfidence(
        level=level,
        engine_label="strong" if level == "high" else "early hint",
        explanation="Engine-reported confidence for the test fixture.",
    )
    return ProcessedInsight.model_validate({
        **example.model_dump(), "insight_id": key, "evidence": evidence, "confidence": confidence,
    })


def _processed(*insights):
    return ProcessedInsights(
        user_id="fixture-profile",
        data_sufficiency="sufficient" if insights else "insufficient_evidence",
        insights=list(insights),
        limitations=[],
    )


def test_suggestions_from_engine_report_are_supported_and_start_form_compatible(report) -> None:
    categories = set()
    for profile in report.users:
        processed = process_profile_insights(profile.user_id, profile)
        response = suggest_experiments(processed)
        assert response == suggest_experiments(processed)
        assert response == suggest_experiments(attach_insight_charts(processed))
        assert response.user_id == profile.user_id
        assert len(response.suggestions) <= 3
        source = {insight.insight_id: insight for insight in processed.insights}
        for suggestion in response.suggestions:
            categories.add(suggestion.category)
            insight = source[suggestion.insight_id]
            assert suggestion.evidence == insight.evidence
            assert suggestion.confidence == insight.confidence
            assert set(insight.limitations) <= set(suggestion.limitations)
            assert suggestion.duration_days == 7
            assert suggestion.status == "suggested"
            assert suggestion.observation_frequency == "daily"
            assert tuple(metric.metric_id for metric in suggestion.tracked_metrics) == (
                insight.evidence.factor, insight.evidence.outcome,
            )
            StartExperiment.model_validate({"title": suggestion.title, "action": suggestion.action})
            assert "keep your usual routine" in suggestion.action
            assert "stop at any time" in suggestion.action
            assert "Missed entries are allowed" in suggestion.completion_criteria.period_end
            assert "does not establish cause" in " ".join(suggestion.limitations)
        assert ExperimentSuggestions.model_validate_json(response.model_dump_json()) == response
    assert categories == {"sleep", "movement", "nutrition", "relaxation", "relationships", "self"}


def test_ranking_prefers_confidence_then_shorter_lag_and_keeps_only_three(example) -> None:
    processed = _processed(
        _insight(example, "first-low", "water", level="moderate"),
        _insight(example, "lagged", "relax_min", lag=1),
        _insight(example, "first-high", "sleep_h"),
        _insight(example, "duplicate", "sleep_h", lag=1),
        _insight(example, "second-high", "exercise_min"),
        _insight(example, "third-high", "people"),
    )
    assert [item.insight_id for item in suggest_experiments(processed).suggestions] == [
        "first-high", "second-high", "third-high",
    ]


def test_duplicate_pairs_and_conflicting_findings_are_filtered(example) -> None:
    opposite = -example.evidence.correlation
    direction = "positive" if opposite > 0 else "negative"
    processed = _processed(
        _insight(example, "relax-first", "relax_min"),
        _insight(example, "relax-duplicate", "relax_min", lag=1),
        _insight(example, "water-a", "water"),
        _insight(
            example, "water-b", "water", correlation=opposite, direction=direction,
            estimate={"name": "r", "value": opposite},
        ),
    )
    assert [item.insight_id for item in suggest_experiments(processed).suggestions] == ["relax-first"]


def test_optional_availability_and_active_experiment_filter(example) -> None:
    processed = _processed(
        _insight(example, "sleep", "sleep_h"),
        _insight(example, "outside", "outside", lag=1),
    )
    assert suggest_experiments(processed, has_active_experiment=True).suggestions == []
    result = suggest_experiments(processed, available_metric_ids={"outside", "mood"})
    assert [item.insight_id for item in result.suggestions] == ["outside"]
    assert "following calendar day" in result.suggestions[0].action


def test_sleep_uses_workbook_category_and_existing_sync(example) -> None:
    result = suggest_experiments(_processed(_insight(example, "sleep", "sleep_h")))
    suggestion = result.suggestions[0]
    assert "previous night's sleep" in suggestion.action
    factor, outcome = suggestion.tracked_metrics
    assert (factor.log_field, factor.unit) == ("Sleep: duration", "duration category")
    assert factor.simulated_wearable_available
    assert outcome.log_field == "Self: mood (1-5)"


def test_observation_templates_restrict_sensitive_topics_to_usual_logging(example) -> None:
    result = suggest_experiments(_processed(_insight(example, "food", "gluten_dairy", "bloating")))
    suggestion = result.suggestions[0]
    assert suggestion.tracked_metrics[0].unit == "yes/no"
    assert suggestion.tracked_metrics[1].unit == "rating (0–10)"
    assert "keep your usual routine" in suggestion.action
    assert "Skip anything" in suggestion.action


def test_missing_unsupported_and_inconsistent_insights_are_skipped(example) -> None:
    assert suggest_experiments(_processed()).suggestions == []
    processed = _processed(
        _insight(example, "weather", "temp"),
        _insight(example, "unknown", "made_up_measure"),
        _insight(example, "unknown-outcome", "sleep_h", "made_up_measure"),
        _insight(example, "missing-estimate", "sleep_h", estimate=None),
        _insight(example, "wrong-count", "relax_min", sample_size=None),
        _insight(example, "missing-confidence", "sleep_h").model_copy(update={"confidence": None}),
    )
    assert suggest_experiments(processed).suggestions == []


def test_shared_mock_matches_suggestion_and_start_shapes() -> None:
    response = ExperimentSuggestions.model_validate_json(MOCK.read_bytes())
    suggestion = response.suggestions[0]
    assert response.user_id == "fixture-profile"
    assert suggestion.suggestion_id == f"{suggestion.insight_id}:observe"
    StartExperiment.model_validate({"title": suggestion.title, "action": suggestion.action})
