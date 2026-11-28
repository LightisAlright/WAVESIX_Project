"""Render validated findings as text cards for the requested profile."""

from typing import TypedDict

from .analytics import AnalyticalFinding, AnalyticsResult


class InsightCard(TypedDict):
    title: str
    summary: str
    evidence: str


def render_insight_cards(user_id: str, result: AnalyticsResult) -> list[InsightCard]:
    """Render findings in provider order for a single profile."""
    if result.user_id != user_id:
        raise ValueError("Analytics result belongs to a different profile")

    return [
        _render_finding(finding, synthetic=result.source == "mock")
        for finding in result.findings
    ]


def _render_finding(finding: AnalyticalFinding, *, synthetic: bool) -> InsightCard:
    factor = finding.factor.replace("_", " ")
    outcome = finding.outcome.replace("_", " ")
    if finding.lag_days == 0:
        timing = "on the same calendar day"
    elif finding.lag_days == 1:
        timing = "1 calendar day later"
    else:
        timing = f"{finding.lag_days} calendar days later"

    title = f"{factor[:1].upper()}{factor[1:]} and {outcome}"
    if synthetic:
        title = f"Synthetic example: {factor} and {outcome}"
    summary = f"The finding compares {factor} with {outcome} measured {timing}."

    reported = finding.evidence
    method = reported.method.replace("_", " ")
    evidence = [f"Reported method: {method}."]
    if reported.sample_size is None:
        evidence.append("The provider did not report a sample size.")
    else:
        evidence.append(f"Reported sample size: {reported.sample_size}.")

    estimate = reported.estimate
    if estimate is None:
        evidence.append("The provider did not report an estimate.")
    else:
        unit = f" {estimate.unit}" if estimate.unit else ""
        evidence.append(f"Reported estimate: {estimate.name} = {estimate.value}{unit}.")

    evidence.append("This finding does not establish cause.")
    if synthetic:
        evidence.insert(0, "Synthetic data for demonstration.")

    return {"title": title, "summary": summary, "evidence": " ".join(evidence)}
