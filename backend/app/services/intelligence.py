"""Assemble report-backed intelligence for a single profile."""

import asyncio
import logging
from collections.abc import Collection
from pathlib import Path
from typing import Literal

from pydantic import BaseModel

from ..config import AISettings, get_ai_settings
from .ai_explanations import ExplanationProvider, ExplanationResult, enhance_insight_explanations
from .chart_data import ChartedInsight, ChartedInsights, attach_insight_charts
from .engine_report import EnginePatternChart, EngineReport
from .experiment_suggestions import ExperimentSuggestion, suggest_experiments
from .insight_evidence import process_profile_insights

logger = logging.getLogger(__name__)
OptionalComponent = Literal["charts", "suggestions", "ai"]


class PatternMetadata(BaseModel):
    id: str | None
    tone: Literal["neutral", "encouraging", "worth_noticing"] | None
    outcome: str | None
    chart: EnginePatternChart


class IntelligenceInsight(ChartedInsight):
    engine_metadata: PatternMetadata
    explanation_source: Literal["ai", "template"]


class IntelligenceResponse(BaseModel):
    user_id: str
    data_sufficiency: Literal["sufficient", "insufficient_evidence"]
    insights: list[IntelligenceInsight]
    limitations: list[str]
    suggestions: list[ExperimentSuggestion]
    report_generated_at: str
    component_failures: list[OptionalComponent]


async def generate_intelligence(
    user_id: str,
    report: EngineReport | str | Path,
    *,
    has_active_experiment: bool = False,
    available_metric_ids: Collection[str] | None = None,
    synthetic_data: bool = False,
    ai_settings: AISettings | None = None,
    ai_provider: ExplanationProvider | None = None,
) -> IntelligenceResponse:
    """Compose B1–B7 from one snapshot and retain deterministic fallbacks."""
    if not isinstance(report, EngineReport):
        report = await asyncio.to_thread(EngineReport.from_json_file, report)
    profile = report.for_profile(user_id)
    processed = process_profile_insights(user_id, profile)
    metadata = {
        (pattern.chart.input, pattern.chart.outcome, pattern.chart.timing): PatternMetadata(
            id=pattern.id, tone=pattern.tone, outcome=pattern.outcome,
            chart=pattern.chart.model_copy(deep=True),
        )
        for pattern in profile.patterns
    }
    if len(metadata) != len(profile.patterns):
        raise ValueError("Engine report contains duplicate pattern comparisons")

    failures: list[OptionalComponent] = []
    try:
        charted = attach_insight_charts(processed)
    except Exception as error:
        _record_failure(failures, "charts", error)
        charted = ChartedInsights(
            user_id=user_id, data_sufficiency=processed.data_sufficiency,
            limitations=processed.limitations,
            insights=[
                ChartedInsight(
                    **insight.model_dump(), chart=None,
                    chart_unavailable_reason="chart_generation_failed",
                )
                for insight in processed.insights
            ],
        )

    try:
        suggestions = suggest_experiments(
            charted, has_active_experiment=has_active_experiment,
            available_metric_ids=available_metric_ids,
        ).suggestions
    except Exception as error:
        _record_failure(failures, "suggestions", error)
        suggestions = []

    explanations = [ExplanationResult(insight) for insight in charted.insights]
    if synthetic_data and charted.insights:
        try:
            settings = ai_settings if ai_settings is not None else get_ai_settings()
            if settings.provider == "ollama":
                explanations = await enhance_insight_explanations(
                    charted.insights, synthetic_data=True, settings=settings, provider=ai_provider,
                )
        except Exception as error:
            _record_failure(failures, "ai", error)

    insights = [
        IntelligenceInsight(
            **result.insight.model_dump(),
            engine_metadata=metadata[
                result.insight.evidence.factor, result.insight.evidence.outcome,
                "day before" if result.insight.evidence.lag_days else "same day",
            ],
            explanation_source=result.source,
        )
        for result in explanations
    ]
    return IntelligenceResponse(
        user_id=user_id,
        data_sufficiency=processed.data_sufficiency,
        insights=insights,
        limitations=processed.limitations,
        suggestions=suggestions,
        report_generated_at=report.meta.generated_at,
        component_failures=failures,
    )


def _record_failure(
    failures: list[OptionalComponent], component: OptionalComponent, error: Exception
) -> None:
    failures.append(component)
    logger.warning("Intelligence %s failed (%s). Using fallback.", component, type(error).__name__)
