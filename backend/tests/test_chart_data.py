from datetime import date
from pathlib import Path

import pytest
from pydantic import ValidationError

from app.api.insights import InsightResponse
from app.services.chart_data import (
    ChartedInsights,
    PatternFrequencyChart,
    attach_insight_charts,
)
from app.services.engine_report import EngineReport
from app.services.insight_evidence import ProcessedInsights, process_profile_insights

REPORT = Path(__file__).resolve().parents[2] / "wavesix_insights.json"
MOCK = Path(__file__).with_name("fixtures") / "chart_pattern_frequency.json"


@pytest.fixture(scope="module")
def report() -> EngineReport:
    return EngineReport.from_json_file(REPORT)


@pytest.fixture
def processed(report: EngineReport) -> ProcessedInsights:
    profile = next(profile for profile in report.users if profile.patterns)
    return process_profile_insights(profile.user_id, profile)


def test_engine_report_generates_frequency_bars_without_changing_the_insights(
    report: EngineReport,
) -> None:
    for profile in report.users:
        processed = process_profile_insights(profile.user_id, profile)
        charted = attach_insight_charts(processed)
        assert charted == attach_insight_charts(processed)
        assert charted.user_id == processed.user_id
        assert charted.data_sufficiency == processed.data_sufficiency
        assert charted.limitations == processed.limitations
        assert ChartedInsights.model_validate_json(charted.model_dump_json()) == charted
        for original, enriched, pattern in zip(
            processed.insights, charted.insights, profile.patterns, strict=True
        ):
            assert enriched.model_dump(exclude={"chart", "chart_unavailable_reason"}) == original.model_dump()
            assert InsightResponse.model_validate(enriched.to_card()).model_dump() == original.to_card()
            chart = enriched.chart
            assert chart is not None
            assert enriched.chart_unavailable_reason is None
            assert chart.chart_type == "bar"
            assert chart.insight_id == original.insight_id
            side = "above" if original.evidence.direction == "positive" else "below"
            assert f"was {side} its average" in chart.description
            assert chart.y_axis.unit == "%"
            assert chart.x_axis.unit is None
            assert chart.sample_size == original.evidence.paired_observations
            group, baseline = chart.points
            assert group.key == "comparison_group"
            assert pattern.chart.groups is not None
            assert group.sample_size == original.evidence.comparison_group_sample_size == pattern.chart.groups[0].days
            assert group.value == pytest.approx(original.evidence.pattern_frequency * 100)
            assert baseline.key == "all_paired_observations"
            assert baseline.sample_size == chart.sample_size
            assert baseline.value == pytest.approx(original.evidence.baseline_frequency * 100)
            assert chart.analysis_start is None and chart.analysis_end is None
            assert chart.missing_observations is None and chart.data_coverage is None
            assert all(item in chart.limitations for item in original.limitations)
            assert all("structured count" not in item for item in chart.limitations)


def test_empty_profile_preserves_insufficient_evidence(report: EngineReport) -> None:
    profile = next(profile for profile in report.users if not profile.patterns)
    processed = process_profile_insights(profile.user_id, profile)

    charted = attach_insight_charts(processed)

    assert charted.insights == []
    assert charted.data_sufficiency == "insufficient_evidence"
    assert charted.limitations == processed.limitations


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        ({"method": "group_mean_difference"}, "unsupported_finding"),
        ({"direction": "undetermined", "correlation": 0.0}, "insufficient_evidence"),
        ({"sample_size": None}, "insufficient_evidence"),
        ({"estimate": None}, "insufficient_evidence"),
        ({"sample_size": 1}, "inconsistent_evidence"),
        ({"comparison_group_sample_size": 999}, "inconsistent_evidence"),
        ({"pattern_frequency": 0.0, "baseline_frequency": 0.5}, "inconsistent_evidence"),
        ({"pattern_frequency": 0.5, "baseline_frequency": 0.5}, "no_reported_difference"),
    ],
)
def test_unavailable_chart_keeps_the_underlying_insight(
    processed: ProcessedInsights, change: dict, reason: str
) -> None:
    payload = processed.model_dump()
    payload["insights"][0]["evidence"].update(change)
    processed = ProcessedInsights.model_validate(payload)

    enriched = attach_insight_charts(processed).insights[0]

    assert enriched.chart is None
    assert enriched.chart_unavailable_reason == reason
    assert enriched.to_card() == processed.insights[0].to_card()


def test_true_zero_is_preserved(processed: ProcessedInsights) -> None:
    payload = processed.model_dump()
    payload["insights"][0]["evidence"]["baseline_frequency"] = 0.0
    chart = attach_insight_charts(ProcessedInsights.model_validate(payload)).insights[0].chart

    assert chart is not None
    assert chart.points[1].value == 0.0
    assert chart.points[1].sample_size == chart.sample_size


def test_legacy_evidence_can_still_build_a_chart_without_group_size(processed: ProcessedInsights) -> None:
    payload = processed.model_dump()
    payload["insights"][0]["evidence"].pop("comparison_group_sample_size")

    chart = attach_insight_charts(ProcessedInsights.model_validate(payload)).insights[0].chart

    assert chart is not None
    assert chart.points[0].sample_size is None
    assert any("structured count" in item for item in chart.limitations)


def test_reported_window_and_coverage_are_carried_through(processed: ProcessedInsights) -> None:
    payload = processed.model_dump()
    payload["insights"][0]["evidence"].update(
        analysis_start=date(2026, 8, 1),
        analysis_end=date(2026, 8, 25),
        missing_observations=2,
        data_coverage=0.8,
    )
    chart = attach_insight_charts(ProcessedInsights.model_validate(payload)).insights[0].chart

    assert chart is not None
    assert chart.model_dump(mode="json")["analysis_start"] == "2026-08-01"
    assert chart.model_dump(mode="json")["analysis_end"] == "2026-08-25"
    assert chart.missing_observations == 2
    assert chart.data_coverage == 0.8


@pytest.mark.parametrize("invalid", [float("nan"), float("inf"), -0.5, 1.01])
def test_invalid_rates_are_rejected_at_the_evidence_boundary(
    processed: ProcessedInsights, invalid: float
) -> None:
    payload = processed.model_dump()
    payload["insights"][0]["evidence"]["pattern_frequency"] = invalid
    with pytest.raises(ValidationError, match="pattern_frequency"):
        ProcessedInsights.model_validate(payload)


def test_shared_mock_is_frontend_ready() -> None:
    chart = PatternFrequencyChart.model_validate_json(MOCK.read_bytes())

    assert chart.points[0].value == 75
    assert chart.points[0].sample_size == 8
    assert chart.points[1].value == 42
    assert chart.points[1].sample_size == chart.sample_size == 24
