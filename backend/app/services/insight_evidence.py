"""Process the engine's reported evidence without re-running its analysis."""

import json
from collections.abc import Sequence
from datetime import date
from hashlib import sha256
from typing import Literal, Protocol

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from .analytics import AnalyticalFinding, AnalyticsResult, StatisticalEvidence
from .insight_templates import InsightCard, render_insight_cards


class _ReportedStats(Protocol):
    days: int
    correlation: float
    avg_difference: float
    hold_rate: float
    baseline_rate: float
    shuffle_p: float
    q_value: float
    consistency: str


class _ReportedChart(Protocol):
    threshold: int | None

    @property
    def comparison_group_sample_size(self) -> int | None: ...


class _ReportedPattern(Protocol):
    trust_text: str

    @property
    def trust(self) -> str: ...

    @property
    def stats(self) -> _ReportedStats: ...

    @property
    def chart(self) -> _ReportedChart: ...

    def to_finding(self) -> AnalyticalFinding: ...


class ProfileEvidence(Protocol):
    """The profile view exposed by the B2 engine report adapter."""

    @property
    def patterns(self) -> Sequence[_ReportedPattern]: ...

    def to_analytics_result(self) -> AnalyticsResult: ...


class InsightEvidence(StatisticalEvidence):
    factor: str
    outcome: str
    lag_days: int = Field(ge=0)
    direction: Literal["positive", "negative", "undetermined"]
    paired_observations: int = Field(ge=1)
    correlation: float = Field(ge=-1, le=1)
    average_difference: float
    pattern_frequency: float = Field(ge=0, le=1)
    baseline_frequency: float = Field(ge=0, le=1)
    shuffle_p_value: float = Field(ge=0, le=1)
    adjusted_q_value: float = Field(ge=0, le=1)
    consistency: str
    comparison_threshold: int | None
    comparison_group_sample_size: int | None = Field(default=None, ge=1)
    analysis_start: date | None = None
    analysis_end: date | None = None
    missing_observations: int | None = Field(default=None, ge=0)
    data_coverage: float | None = Field(default=None, ge=0, le=1)


class InsightConfidence(BaseModel):
    level: Literal["high", "moderate"]
    engine_label: Literal["strong", "early hint"]
    explanation: str


class ProcessedInsight(BaseModel):
    insight_id: str
    title: str
    summary: str
    evidence: InsightEvidence
    confidence: InsightConfidence
    limitations: list[str]
    data_sufficiency: Literal["sufficient"] = "sufficient"
    evidence_text: str

    def to_card(self) -> InsightCard:
        """Project the rich result onto the established three-string card."""
        return {"title": self.title, "summary": self.summary, "evidence": self.evidence_text}


class ProcessedInsights(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")

    user_id: str
    data_sufficiency: Literal["sufficient", "insufficient_evidence"]
    insights: list[ProcessedInsight]
    limitations: list[str]


_CONFIDENCE = {
    "strong": InsightConfidence(
        level="high",
        engine_label="strong",
        explanation="The engine rated this pattern as strong and found it in both halves of the observed period.",
    ),
    "early hint": InsightConfidence(
        level="moderate",
        engine_label="early hint",
        explanation="The engine rated this as an early hint. More paired logs could help clarify it.",
    ),
}
_KNOWN_CONSISTENCY = {"holds in both halves", "not enough to split"}
_DIRECTION_TEXT = {
    "positive": "Higher values tended to go together in the paired logs.",
    "negative": "Higher values of one measure tended to go with lower values of the other.",
    "undetermined": "The reported correlation does not indicate a direction.",
}
_CAUTION = "This finding does not establish cause."
_UNSUPPORTED = "A pattern was withheld because its reported confidence or evidence could not be verified."


def process_profile_insights(user_id: str, profile: ProfileEvidence) -> ProcessedInsights:
    """Enrich B3 cards for one profile using the matching B2 source patterns."""
    result = profile.to_analytics_result()
    cards = render_insight_cards(user_id, result)
    limitations = list(result.limitations)
    insights = []

    if result.source != "engine" or len(result.findings) != len(profile.patterns):
        limitations.append(_UNSUPPORTED)
    else:
        for finding, pattern, card in zip(result.findings, profile.patterns, cards, strict=True):
            insight = _process_finding(user_id, finding, pattern, card)
            if insight is not None:
                insights.append(insight)
            elif _UNSUPPORTED not in limitations:
                limitations.append(_UNSUPPORTED)

    if not insights and not limitations:
        limitations.append("No supported personal pattern is available for this profile.")
    return ProcessedInsights(
        user_id=user_id,
        data_sufficiency="sufficient" if insights else "insufficient_evidence",
        insights=insights,
        limitations=limitations,
    )


def _process_finding(
    user_id: str, finding: AnalyticalFinding, pattern: _ReportedPattern, card: InsightCard
) -> ProcessedInsight | None:
    confidence = _CONFIDENCE.get(pattern.trust)
    stats = pattern.stats
    estimate = finding.evidence.estimate
    if (
        confidence is None
        or stats.consistency not in _KNOWN_CONSISTENCY
        or (pattern.trust == "strong" and stats.consistency != "holds in both halves")
        or (stats.correlation > 0 and stats.avg_difference < 0)
        or (stats.correlation < 0 and stats.avg_difference > 0)
        or estimate is None
        or finding.evidence.sample_size != stats.days
        or estimate.value != stats.correlation
        or finding != pattern.to_finding()
    ):
        return None

    direction: Literal["positive", "negative", "undetermined"] = "undetermined"
    if stats.correlation > 0:
        direction = "positive"
    elif stats.correlation < 0:
        direction = "negative"
    try:
        evidence = InsightEvidence(
            **finding.evidence.model_dump(),
            factor=finding.factor,
            outcome=finding.outcome,
            lag_days=finding.lag_days,
            direction=direction,
            paired_observations=stats.days,
            correlation=stats.correlation,
            average_difference=stats.avg_difference,
            pattern_frequency=stats.hold_rate,
            baseline_frequency=stats.baseline_rate,
            shuffle_p_value=stats.shuffle_p,
            adjusted_q_value=stats.q_value,
            consistency=stats.consistency,
            comparison_threshold=pattern.chart.threshold,
            comparison_group_sample_size=pattern.chart.comparison_group_sample_size,
        )
    except ValidationError:
        return None

    caveats = [
        *finding.limitations,
        "The report does not give a complete analysis window or a coverage denominator.",
        "Chance or other factors can still influence the result after adjustment for multiple comparisons.",
    ]
    if stats.consistency == "not enough to split":
        caveats.append("The engine had too few observations to check the pattern across two periods.")
    if finding.factor in {"temp", "sunny"}:
        caveats.append(
            "The profiles shared the same regional weather, so other conditions may explain the pattern."
        )
        if "may just reflect the heat wave or cold snap" in pattern.trust_text:
            caveats.append("The engine flagged the heat-wave and cold-snap weeks as a possible explanation.")
    frequency = (
        f"The reported outcome pattern appeared in {stats.hold_rate:.0%} "
        f"of the comparison group and {stats.baseline_rate:.0%} across all paired observations."
    )
    identity = json.dumps([user_id, finding.factor, finding.outcome, finding.lag_days])
    return ProcessedInsight(
        insight_id=sha256(identity.encode("utf-8")).hexdigest(),
        title=card["title"],
        summary=f"{card['summary']} {_DIRECTION_TEXT[direction]}",
        evidence=evidence,
        confidence=confidence.model_copy(),
        limitations=[_CAUTION, *caveats],
        evidence_text=" ".join([
            card["evidence"],
            frequency,
            confidence.explanation,
            *caveats,
        ]),
    )
