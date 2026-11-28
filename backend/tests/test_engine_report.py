import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from app.api.insights import InsightResponse
from app.services.analytics import AnalyticsResult
from app.services.engine_report import EngineReport
from app.services.insight_templates import render_insight_cards

REPORT = Path(__file__).resolve().parents[2] / "wavesix_insights.json"


def test_report_maps_all_published_patterns_in_provider_order() -> None:
    report = EngineReport.from_json_file(REPORT)
    raw = json.loads(REPORT.read_text(encoding="utf-8"))
    assert report.meta.generated_at == raw["meta"]["generated_at"]
    assert len(report.users) == raw["meta"]["users"]

    timings = set()
    for user in raw["users"]:
        profile = report.for_profile(user["user_id"])
        result = profile.to_analytics_result()
        assert result.user_id == user["user_id"]
        assert result.source == "engine"
        assert profile.tests_run == user["tests_run"]
        assert len(result.findings) == len(user["patterns"])
        assert AnalyticsResult.model_validate_json(result.model_dump_json()) == result

        for finding, preserved, pattern in zip(
            result.findings, profile.patterns, user["patterns"], strict=True
        ):
            chart, stats = pattern["chart"], pattern["stats"]
            timings.add(chart["timing"])
            assert (finding.factor, finding.outcome) == (chart["input"], chart["outcome"])
            assert finding.lag_days == {"same day": 0, "day before": 1}[chart["timing"]]
            assert finding.evidence.sample_size == stats["days"]
            assert finding.evidence.estimate is not None
            assert finding.evidence.estimate.value == stats["correlation"]
            assert preserved.stats.model_dump() == stats
            assert preserved.chart.model_dump() == chart
            assert preserved.trust == pattern["trust"]
            assert preserved.trust_text == pattern["trust_text"]
            assert preserved.evidence == pattern["evidence"]
    assert timings == {"same day", "day before"}


def test_generated_cards_only_use_the_selected_profile() -> None:
    report = EngineReport.from_json_file(REPORT)
    selected, other = [profile for profile in report.users if profile.patterns][:2]

    result = report.for_profile(selected.user_id).to_analytics_result()
    cards = render_insight_cards(selected.user_id, result)

    assert len(cards) == len(selected.patterns)
    assert all(InsightResponse.model_validate(card).model_dump() == card for card in cards)
    with pytest.raises(ValueError, match="different profile"):
        render_insight_cards(other.user_id, result)


def test_empty_profile_and_unknown_profile_are_distinct() -> None:
    report = EngineReport.from_json_file(REPORT)
    profile = next(profile for profile in report.users if not profile.patterns)
    result = report.for_profile(profile.user_id).to_analytics_result()

    assert result.findings == []
    assert result.limitations == [
        "The engine report did not publish a personal pattern for this profile."
    ]
    with pytest.raises(KeyError, match="U99"):
        report.for_profile("U99")


def test_duplicate_profile_ids_are_rejected() -> None:
    profile = {"user_id": "U06", "patterns": [], "tests_run": 0}

    with pytest.raises(ValidationError, match="duplicate profile IDs"):
        EngineReport.model_validate({
            "meta": {"generated_at": "2026-08-01T00:00:00+00:00"},
            "users": [profile, profile],
        })


@pytest.mark.parametrize(
    ("field", "value"),
    [("days", 0), ("days", "12"), ("correlation", float("nan")), ("q_value", 1.2)],
)
def test_invalid_evidence_is_rejected(field: str, value: object) -> None:
    raw = json.loads(REPORT.read_text(encoding="utf-8"))
    profile = next(profile for profile in raw["users"] if profile["patterns"])
    profile["patterns"][0]["stats"][field] = value

    with pytest.raises(ValidationError, match=field):
        EngineReport.model_validate(raw)
