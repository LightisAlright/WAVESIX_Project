"""Adapt batch-engine reports to the B1 analytics contract."""

from datetime import date
from pathlib import Path
from typing import Annotated, Literal, Self

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, StringConstraints, model_validator

from .analytics import (
    AnalyticalFinding,
    AnalyticsResult,
    EffectEstimate,
    StatisticalEvidence,
)

NonBlank = Annotated[str, StringConstraints(pattern=r"\S")]
Probability = Annotated[float, Field(ge=0, le=1)]


def _iso_date(value: str) -> str:
    if date.fromisoformat(value).isoformat() != value:
        raise ValueError("Timeline date must use YYYY-MM-DD")
    return value


class _ReportModel(BaseModel):
    # The report also contains profile metadata and community and first-week cards.
    model_config = ConfigDict(strict=True, allow_inf_nan=False)


class EngineReportMetadata(_ReportModel):
    generated_at: NonBlank
    schema_version: Literal[1, 2] | None = None


class EnginePatternStats(_ReportModel):
    days: int = Field(ge=1)
    correlation: float = Field(ge=-1, le=1)
    avg_difference: float
    hold_rate: Probability
    baseline_rate: Probability
    shuffle_p: Probability
    q_value: Probability
    consistency: NonBlank


class EngineTimelinePoint(_ReportModel):
    date: Annotated[str, AfterValidator(_iso_date)]
    high: bool
    value: float = Field(ge=0)


class EngineChartGroup(_ReportModel):
    label: NonBlank
    average: float = Field(ge=0)
    days: int = Field(ge=1)


class EnginePatternChart(_ReportModel):
    input: NonBlank
    outcome: NonBlank
    timing: Literal["same day", "day before"]
    threshold: int | None
    scale_max: int | None = Field(default=None, gt=0)
    timeline: list[EngineTimelinePoint] | None = None
    average: float | None = Field(default=None, ge=0)
    groups: list[EngineChartGroup] | None = Field(default=None, min_length=2, max_length=2)

    @property
    def comparison_group_sample_size(self) -> int | None:
        return self.groups[0].days if self.groups else None

    @model_validator(mode="after")
    def validate_chart_values(self) -> Self:
        if self.timeline:
            dates = [point.date for point in self.timeline]
            if dates != sorted(set(dates)):
                raise ValueError("Timeline dates must be unique and chronological")

        if self.scale_max is not None:
            values = [point.value for point in self.timeline or []]
            values.extend(group.average for group in self.groups or [])
            if self.average is not None:
                values.append(self.average)
            if any(value > self.scale_max for value in values):
                raise ValueError("Chart values must fit the reported outcome scale")
        return self


class EnginePattern(_ReportModel):
    type: Literal["pattern"]
    trust: Literal["strong", "early hint"]
    title: NonBlank
    pattern: NonBlank
    evidence: NonBlank
    trust_text: NonBlank
    chart: EnginePatternChart
    stats: EnginePatternStats
    id: NonBlank | None = None
    tone: Literal["neutral", "encouraging", "worth_noticing"] | None = None
    outcome: NonBlank | None = None

    @model_validator(mode="after")
    def validate_reported_chart(self) -> Self:
        if self.outcome is not None and self.outcome != self.chart.outcome:
            raise ValueError("Pattern outcome does not match the chart outcome")
        if self.chart.groups and sum(group.days for group in self.chart.groups) != self.stats.days:
            raise ValueError("Chart group counts must add up to the reported paired days")
        if self.chart.timeline is not None and len(self.chart.timeline) > self.stats.days:
            raise ValueError("Chart timeline exceeds the reported paired days")
        return self

    def to_finding(self) -> AnalyticalFinding:
        return AnalyticalFinding(
            factor=self.chart.input,
            outcome=self.chart.outcome,
            lag_days=0 if self.chart.timing == "same day" else 1,
            evidence=StatisticalEvidence(
                method="pearson_correlation",
                sample_size=self.stats.days,
                estimate=EffectEstimate(name="r", value=self.stats.correlation),
            ),
        )


class EngineProfile(_ReportModel):
    user_id: NonBlank
    patterns: list[EnginePattern]
    tests_run: int = Field(ge=0)

    def to_analytics_result(self) -> AnalyticsResult:
        limitations = []
        if not self.patterns:
            limitations.append("The engine report did not publish a personal pattern for this profile.")
        return AnalyticsResult(
            user_id=self.user_id,
            source="engine",
            findings=[pattern.to_finding() for pattern in self.patterns],
            limitations=limitations,
        )


class EngineReport(_ReportModel):
    """A precomputed snapshot. Lookups are scoped to one exact profile ID."""

    meta: EngineReportMetadata
    users: list[EngineProfile]

    @classmethod
    def from_json_file(cls, path: str | Path) -> Self:
        return cls.model_validate_json(Path(path).read_bytes())

    @model_validator(mode="after")
    def validate_unique_profiles(self) -> Self:
        ids = [profile.user_id for profile in self.users]
        if len(ids) != len(set(ids)):
            raise ValueError("Engine report contains duplicate profile IDs")
        return self

    def for_profile(self, user_id: str) -> EngineProfile:
        for profile in self.users:
            if profile.user_id == user_id:
                return profile
        raise KeyError(user_id)
