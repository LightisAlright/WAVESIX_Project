"""Build chart payloads from the evidence already processed by B4."""

from datetime import date
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from .insight_evidence import ProcessedInsight, ProcessedInsights

ChartUnavailableReason = Literal[
    "unsupported_finding", "insufficient_evidence", "inconsistent_evidence",
    "no_reported_difference", "chart_generation_failed",
]


class ChartAxis(BaseModel):
    label: str
    unit: str | None


class FrequencyBar(BaseModel):
    key: Literal["comparison_group", "all_paired_observations"]
    label: str
    value: float = Field(ge=0, le=100)
    sample_size: int | None = Field(ge=1)


class PatternFrequencyChart(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False)

    chart_id: str
    insight_id: str
    chart_type: Literal["bar"] = "bar"
    title: str
    description: str
    x_axis: ChartAxis
    y_axis: ChartAxis
    points: tuple[FrequencyBar, FrequencyBar]
    sample_size: int = Field(ge=1)
    analysis_start: date | None
    analysis_end: date | None
    missing_observations: int | None
    data_coverage: float | None = Field(ge=0, le=1)
    limitations: list[str]


class ChartedInsight(ProcessedInsight):
    chart: PatternFrequencyChart | None
    chart_unavailable_reason: ChartUnavailableReason | None


class ChartedInsights(BaseModel):
    user_id: str
    data_sufficiency: Literal["sufficient", "insufficient_evidence"]
    insights: list[ChartedInsight]
    limitations: list[str]


def attach_insight_charts(processed: ProcessedInsights) -> ChartedInsights:
    """Attach at most one primary chart without filtering or ranking the insights."""
    charted = []
    for insight in processed.insights:
        chart, reason = _frequency_chart(insight, processed.data_sufficiency)
        charted.append(
            ChartedInsight(**insight.model_dump(), chart=chart, chart_unavailable_reason=reason)
        )
    return ChartedInsights(
        user_id=processed.user_id,
        data_sufficiency=processed.data_sufficiency,
        insights=charted,
        limitations=processed.limitations,
    )


def _frequency_chart(
    insight: ProcessedInsight, data_sufficiency: Literal["sufficient", "insufficient_evidence"]
) -> tuple[PatternFrequencyChart | None, ChartUnavailableReason | None]:
    evidence = insight.evidence
    comparison_size = evidence.comparison_group_sample_size
    if data_sufficiency == "insufficient_evidence":
        return None, "insufficient_evidence"
    if evidence.method != "pearson_correlation":
        return None, "unsupported_finding"
    if (
        evidence.direction == "undetermined"
        or evidence.sample_size is None
        or evidence.estimate is None
    ):
        return None, "insufficient_evidence"
    if (
        evidence.sample_size != evidence.paired_observations
        or (comparison_size is not None and comparison_size >= evidence.paired_observations)
        or evidence.pattern_frequency < evidence.baseline_frequency
        or evidence.correlation == 0
        or (evidence.correlation > 0) != (evidence.direction == "positive")
    ):
        return None, "inconsistent_evidence"
    if evidence.pattern_frequency == evidence.baseline_frequency:
        return None, "no_reported_difference"

    outcome = evidence.outcome.replace("_", " ")
    side = "above" if evidence.direction == "positive" else "below"
    points = (
        FrequencyBar(
            key="comparison_group",
            label="Comparison group",
            value=float(Decimal(str(evidence.pattern_frequency)) * 100),
            sample_size=comparison_size,
        ),
        FrequencyBar(
            key="all_paired_observations",
            label="All paired observations",
            value=float(Decimal(str(evidence.baseline_frequency)) * 100),
            sample_size=evidence.paired_observations,
        ),
    )
    limitations = list(insight.limitations)
    if comparison_size is None:
        limitations.append("The engine does not provide a structured count for the comparison group.")
    return PatternFrequencyChart(
        chart_id=f"{insight.insight_id}:pattern-frequency",
        insight_id=insight.insight_id,
        title="How often the pattern appeared",
        description=(
            f"Share of observations where {outcome} was {side} its average across the paired logs. "
            "The comparison group is included in all paired observations."
        ),
        x_axis=ChartAxis(label="Observation group", unit=None),
        y_axis=ChartAxis(label="Share of observations", unit="%"),
        points=points,
        sample_size=evidence.paired_observations,
        analysis_start=evidence.analysis_start,
        analysis_end=evidence.analysis_end,
        missing_observations=evidence.missing_observations,
        data_coverage=evidence.data_coverage,
        limitations=limitations,
    ), None
