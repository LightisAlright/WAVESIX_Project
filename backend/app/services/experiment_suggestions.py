"""Suggest optional observations using the evidence in existing B4 insights."""

from collections import defaultdict
from collections.abc import Collection, Sequence
from typing import Literal, Protocol

from pydantic import BaseModel, ConfigDict

from .insight_evidence import InsightConfidence, InsightEvidence, ProcessedInsight

WellbeingCategory = Literal["sleep", "movement", "nutrition", "relaxation", "relationships", "self"]


class InsightCollection(Protocol):
    user_id: str

    @property
    def data_sufficiency(self) -> str: ...

    @property
    def insights(self) -> Sequence[ProcessedInsight]: ...


class TrackedMetric(BaseModel):
    model_config = ConfigDict(frozen=True)

    metric_id: str
    log_field: str
    label: str
    unit: str
    category: WellbeingCategory
    simulated_wearable_available: bool = False


class CompletionCriteria(BaseModel):
    period_end: str
    data_sufficiency: str
    outcome: str


class ExperimentSuggestion(BaseModel):
    suggestion_id: str
    insight_id: str
    status: Literal["suggested"] = "suggested"
    title: str
    description: str
    action: str
    category: WellbeingCategory
    objective: str
    reason: str
    hypothesis: str
    duration_days: Literal[7] = 7
    tracked_metrics: tuple[TrackedMetric, TrackedMetric]
    observation_frequency: Literal["daily"] = "daily"
    completion_criteria: CompletionCriteria
    evidence: InsightEvidence
    confidence: InsightConfidence
    limitations: list[str]


class ExperimentSuggestions(BaseModel):
    user_id: str
    suggestions: list[ExperimentSuggestion]


_METRIC_DEFINITIONS = (
    ("sleep_h", "Sleep: duration", "sleep duration", "duration category", "sleep", True),
    ("sleep_q", "Sleep: quality", "sleep quality", "quality category", "sleep", False),
    ("steps", "Movement: steps", "steps", "steps", "movement", True),
    ("walk_min", "Movement: minutes walked", "walking time", "minutes", "movement", False),
    ("exercise_min", "Movement: exercise minutes", "exercise time", "minutes", "movement", False),
    ("outside", "Weather: minutes spent outside", "time outside", "minutes", "movement", False),
    ("water", "Nutrition: water glasses", "water intake", "glasses", "nutrition", False),
    ("caffeine", "Nutrition: caffeine drinks", "caffeine drinks", "drinks", "nutrition", False),
    ("alcohol", "Nutrition: alcohol units", "alcohol intake", "units", "nutrition", False),
    ("gluten_dairy", "Nutrition: gluten or dairy eaten", "gluten or dairy eaten", "yes/no", "nutrition", False),
    ("meat", "Nutrition: meat eaten", "meat eaten", "yes/no", "nutrition", False),
    ("relax_min", "Relaxation: minutes", "relaxation time", "minutes", "relaxation", False),
    ("people", "Relationships: people seen face to face", "face-to-face contact", "people category", "relationships", False),
    ("nourish", "Relationships: how nourishing (1-5)", "how nourishing contact felt", "rating (1–5)", "relationships", False),
    ("stress", "Self: stress (1-5)", "stress", "rating (1–5)", "self", False),
    ("mood", "Self: mood (1-5)", "mood", "rating (1–5)", "self", False),
    ("energy", "Self: energy (1-5)", "energy", "rating (1–5)", "self", False),
    ("pain", "Self: pain (0-10)", "pain", "rating (0–10)", "self", False),
    ("bloating", "Self: bloating (0-10)", "bloating", "rating (0–10)", "self", False),
)
_METRICS = {
    key: TrackedMetric(
        metric_id=key, log_field=field, label=label, unit=unit, category=category,
        simulated_wearable_available=wearable,
    )
    for key, field, label, unit, category, wearable in _METRIC_DEFINITIONS
}
_OUTCOMES = {"mood", "energy", "stress", "pain", "bloating"}
_MATCHING_LABELS = {"high": "strong", "moderate": "early hint"}
_MAX_SUGGESTIONS = 3


def suggest_experiments(
    processed: InsightCollection,
    *,
    has_active_experiment: bool = False,
    available_metric_ids: Collection[str] | None = None,
) -> ExperimentSuggestions:
    """Return up to three observations for the profile selected upstream."""
    output = ExperimentSuggestions(user_id=processed.user_id, suggestions=[])
    if has_active_experiment or processed.data_sufficiency != "sufficient":
        return output

    candidates = [
        insight for insight in processed.insights if _eligible(insight, available_metric_ids)
    ]
    directions: dict[tuple[str, str, int], set[str]] = defaultdict(set)
    for insight in candidates:
        evidence = insight.evidence
        directions[_comparison_key(evidence)].add(evidence.direction)

    candidates.sort(
        key=lambda insight: (insight.confidence.level != "high", insight.evidence.lag_days)
    )
    included: set[frozenset[str]] = set()
    for insight in candidates:
        evidence = insight.evidence
        pair = frozenset((evidence.factor, evidence.outcome))
        if pair in included or len(directions[_comparison_key(evidence)]) > 1:
            continue
        output.suggestions.append(_suggestion(insight))
        included.add(pair)
        if len(output.suggestions) == _MAX_SUGGESTIONS:
            break
    return output


def _comparison_key(evidence: InsightEvidence) -> tuple[str, str, int]:
    if evidence.lag_days == 0 and evidence.factor > evidence.outcome:
        return evidence.outcome, evidence.factor, 0
    return evidence.factor, evidence.outcome, evidence.lag_days


def _eligible(insight: ProcessedInsight, available_metric_ids: Collection[str] | None) -> bool:
    evidence = insight.evidence
    confidence = insight.confidence
    return (
        insight.data_sufficiency == "sufficient"
        and confidence is not None
        and _MATCHING_LABELS.get(confidence.level) == confidence.engine_label
        and evidence.factor in _METRICS
        and evidence.outcome in _OUTCOMES
        and evidence.factor != evidence.outcome
        and evidence.lag_days in {0, 1}
        and evidence.method == "pearson_correlation"
        and evidence.sample_size == evidence.paired_observations
        and evidence.estimate is not None
        and evidence.estimate.value == evidence.correlation
        and (
            (evidence.direction == "positive" and evidence.correlation > 0)
            or (evidence.direction == "negative" and evidence.correlation < 0)
        )
        and (available_metric_ids is None or {evidence.factor, evidence.outcome}.issubset(available_metric_ids))
    )


def _suggestion(insight: ProcessedInsight) -> ExperimentSuggestion:
    evidence = insight.evidence
    factor, outcome = _METRICS[evidence.factor], _METRICS[evidence.outcome]
    if evidence.lag_days:
        timing = "Pair each day's first entry with the outcome on the following calendar day."
    elif factor.category == "sleep":
        timing = "Log the previous night's sleep and the daytime outcome under the same date."
    else:
        timing = "Use both entries from the same calendar day."

    action = (
        f"For seven days, keep your usual routine and record {factor.label} and "
        f"{outcome.label} in your daily log. {timing} Skip anything you would rather "
        "leave unlogged. You can stop at any time."
    )
    direction = "same" if evidence.direction == "positive" else "opposite"
    return ExperimentSuggestion(
        suggestion_id=f"{insight.insight_id}:observe",
        insight_id=insight.insight_id,
        title=f"Observe {factor.label} and {outcome.label}",
        description="An optional seven-day observation using your usual daily logs.",
        action=action,
        category=factor.category,
        objective=f"Explore whether {factor.label} and {outcome.label} show a similar pattern in new logs.",
        reason="Your earlier paired logs showed an association between these measures.",
        hypothesis=f"Check whether the two measures still tend to vary in the {direction} direction.",
        tracked_metrics=(factor, outcome),
        completion_criteria=CompletionCriteria(
            period_end="The observation period ends after seven days. Missed entries are allowed.",
            data_sufficiency="Evaluation uses only correctly timed pairs with both values recorded.",
            outcome="Evaluation may later describe whether the new observations were consistent with the earlier pattern.",
        ),
        evidence=evidence,
        confidence=insight.confidence,
        limitations=[
            *insight.limitations,
            "A short observation can leave too few paired entries to evaluate the pattern.",
        ],
    )
