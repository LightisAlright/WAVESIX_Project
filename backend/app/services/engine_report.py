"""Adapt the v1 batch engine's JSON report to the B1 analytics contract."""

from pathlib import Path
from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from .analytics import (
    AnalyticalFinding,
    AnalyticsResult,
    EffectEstimate,
    StatisticalEvidence,
)

NonBlank = Annotated[str, StringConstraints(pattern=r"\S")]
Probability = Annotated[float, Field(ge=0, le=1)]


class _ReportModel(BaseModel):
    # The report also contains profile metadata and community and first-week cards.
    model_config = ConfigDict(strict=True, allow_inf_nan=False)


class EngineReportMetadata(_ReportModel):
    generated_at: NonBlank


class EnginePatternStats(_ReportModel):
    days: int = Field(ge=1)
    correlation: float = Field(ge=-1, le=1)
    avg_difference: float
    hold_rate: Probability
    baseline_rate: Probability
    shuffle_p: Probability
    q_value: Probability
    consistency: NonBlank


class EnginePatternChart(_ReportModel):
    input: NonBlank
    outcome: NonBlank
    timing: Literal["same day", "day before"]
    threshold: int | None


class EnginePattern(_ReportModel):
    type: Literal["pattern"]
    trust: Literal["strong", "early hint"]
    title: NonBlank
    pattern: NonBlank
    evidence: NonBlank
    trust_text: NonBlank
    chart: EnginePatternChart
    stats: EnginePatternStats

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
