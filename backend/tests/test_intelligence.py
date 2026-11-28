import asyncio
import json
from pathlib import Path
from unittest.mock import AsyncMock

import pytest
from pydantic import ValidationError

from app.api.insights import InsightResponse
from app.config import AISettings
from app.services import intelligence
from app.services.chart_data import attach_insight_charts
from app.services.engine_report import EngineReport
from app.services.experiment_suggestions import suggest_experiments
from app.services.insight_evidence import process_profile_insights
from app.services.intelligence import IntelligenceResponse, generate_intelligence

REPORT = Path(__file__).resolve().parents[2] / "wavesix_insights.json"
FIXTURES = Path(__file__).with_name("fixtures")


@pytest.fixture(params=[1, 2])
def snapshot(request):
    payload = json.loads(REPORT.read_text(encoding="utf-8"))
    if request.param == 1:
        for user in payload["users"]:
            for pattern in user["patterns"]:
                for field in ("id", "tone", "outcome"):
                    del pattern[field]
                for field in ("scale_max", "timeline", "average", "groups"):
                    del pattern["chart"][field]
    return request.param, EngineReport.model_validate(payload)


def test_complete_reports_preserve_evidence_counts_and_suggestions(snapshot) -> None:
    version, report = snapshot

    async def run():
        charts = suggestions = 0
        for profile in report.users:
            existing = attach_insight_charts(process_profile_insights(profile.user_id, profile))
            result = await generate_intelligence(profile.user_id, report)
            assert await generate_intelligence(profile.user_id, report) == result
            assert result.user_id == profile.user_id
            assert result.data_sufficiency == existing.data_sufficiency
            assert (result.data_sufficiency == "sufficient") == bool(profile.patterns)
            assert result.suggestions == suggest_experiments(existing).suggestions
            assert len(result.suggestions) <= 3
            assert result.component_failures == []
            assert IntelligenceResponse.model_validate_json(result.model_dump_json()) == result
            for pattern, before, item in zip(profile.patterns, existing.insights, result.insights, strict=True):
                assert item.evidence == before.evidence
                assert item.confidence == before.confidence
                assert item.chart == before.chart
                assert item.chart is not None
                assert item.chart.points[0].sample_size == pattern.chart.comparison_group_sample_size
                assert (item.chart.points[0].sample_size is None) == (version == 1)
                assert item.engine_metadata.chart == pattern.chart
                assert item.engine_metadata.id == pattern.id
                assert item.explanation_source == "template"
                assert InsightResponse.model_validate(item.to_card()).model_dump() == before.to_card()
                charts += 1
            suggestions += len(result.suggestions)
        assert (len(report.users), charts, suggestions) == (20, 35, 24)

    asyncio.run(run())


@pytest.fixture
def eligible_profile():
    report = EngineReport.from_json_file(REPORT)
    return report, next(p.user_id for p in report.users if any(
        item.chart.input == "sleep_h" and item.chart.outcome == "energy" for item in p.patterns
    ))


@pytest.mark.parametrize("state", ["enabled", "disabled", "unavailable", "invalid", "timeout", "hosted"])
def test_optional_ai_preserves_existing_fields(eligible_profile, state) -> None:
    report, user_id = eligible_profile
    baseline = asyncio.run(generate_intelligence(user_id, report))

    async def choose(choices):
        if state == "unavailable":
            raise ConnectionError
        if state == "invalid":
            return "not JSON"
        if state == "timeout":
            await asyncio.sleep(1)
        return json.dumps({"summaries": {slot: variants[0] for slot, variants in choices.items()}})

    provider = type("Provider", (), {"select_summaries": AsyncMock(side_effect=choose)})()
    result = asyncio.run(generate_intelligence(
        user_id, report, synthetic_data=True, ai_provider=provider,
        ai_settings=AISettings(
            enabled=state != "disabled", provider="openai" if state == "hosted" else "ollama",
            timeout_seconds=0.02 if state == "timeout" else 5,
        ),
    ))
    if state in {"disabled", "hosted"}:
        provider.select_summaries.assert_not_awaited()
    if state != "enabled":
        assert result == baseline
    else:
        assert any(item.explanation_source == "ai" for item in result.insights)
        assert result.suggestions == baseline.suggestions
        for enhanced, original in zip(result.insights, baseline.insights, strict=True):
            excluded = {"summary", "explanation_source"}
            assert enhanced.model_dump(exclude=excluded) == original.model_dump(exclude=excluded)


def test_optional_component_failures_keep_insights(eligible_profile, monkeypatch) -> None:
    report, user_id = eligible_profile

    def unavailable(*args, **kwargs):
        raise RuntimeError("component unavailable")

    monkeypatch.setattr(intelligence, "attach_insight_charts", unavailable)
    monkeypatch.setattr(intelligence, "suggest_experiments", unavailable)
    monkeypatch.setattr(intelligence, "enhance_insight_explanations", unavailable)
    result = asyncio.run(generate_intelligence(
        user_id, report, synthetic_data=True, ai_settings=AISettings(enabled=True),
    ))
    assert result.component_failures == ["charts", "suggestions", "ai"]
    assert result.insights and result.suggestions == []
    assert all(i.chart_unavailable_reason == "chart_generation_failed" for i in result.insights)
    assert all(i.explanation_source == "template" for i in result.insights)


def test_reused_snapshot_is_not_mutated(eligible_profile) -> None:
    report, user_id = eligible_profile
    original = report.model_dump()
    result = asyncio.run(generate_intelligence(user_id, report, has_active_experiment=True))
    assert result.suggestions == []
    assert asyncio.run(generate_intelligence(user_id, report, available_metric_ids=set())).suggestions == []
    result.insights[0].engine_metadata.chart.timeline.clear()
    assert report.model_dump() == original
    next_id = next(profile.user_id for profile in report.users if profile.user_id != user_id)
    assert asyncio.run(generate_intelligence(next_id, report)) == asyncio.run(
        generate_intelligence(next_id, REPORT)
    )


def test_missing_invalid_and_unknown_are_distinct(tmp_path) -> None:
    with pytest.raises(FileNotFoundError):
        asyncio.run(generate_intelligence("U06", tmp_path / "missing.json"))
    with pytest.raises(KeyError, match="unknown"):
        asyncio.run(generate_intelligence("unknown", REPORT))
    path = tmp_path / "bad.json"
    for payload in ("not JSON", '{"meta":{"generated_at":"today","schema_version":3},"users":[]}'):
        path.write_text(payload, encoding="utf-8")
        with pytest.raises(ValidationError):
            asyncio.run(generate_intelligence("U06", path))
    raw = json.loads(REPORT.read_text(encoding="utf-8"))
    first = next(pattern for u in raw["users"] for pattern in u["patterns"])
    first["stats"]["correlation"] = float("inf")
    path.write_text(json.dumps(raw), encoding="utf-8")
    with pytest.raises(ValidationError):
        asyncio.run(generate_intelligence("U06", path))


def test_required_component_failure_propagates(eligible_profile, monkeypatch) -> None:
    report, user_id = eligible_profile

    def broken(*args):
        raise RuntimeError("core failure")

    monkeypatch.setattr(intelligence, "process_profile_insights", broken)
    with pytest.raises(RuntimeError, match="core failure"):
        asyncio.run(generate_intelligence(user_id, report))


@pytest.mark.parametrize("name", ["intelligence_v2", "intelligence_insufficient", "intelligence_v1"])
def test_example_payloads_are_valid(name) -> None:
    example = IntelligenceResponse.model_validate_json((FIXTURES / f"{name}.json").read_bytes())
    if name != "intelligence_v1":
        assert example == asyncio.run(generate_intelligence(example.user_id, REPORT))
