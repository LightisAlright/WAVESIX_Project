"""Internal handoff between historical logs and a statistics provider."""

from datetime import date
from typing import Literal, Protocol

from pydantic import BaseModel, ConfigDict, Field

Measurement = int | float | str | bool | None
_CONTRACT_CONFIG = ConfigDict(strict=True, extra="forbid", allow_inf_nan=False)


class HistoricalLog(BaseModel):
    """Named measurements for a profile's local calendar date."""

    model_config = _CONTRACT_CONFIG

    date: date
    measurements: dict[str, Measurement]


class AnalyticsRequest(BaseModel):
    model_config = _CONTRACT_CONFIG

    user_id: str = Field(min_length=1)
    logs: list[HistoricalLog]


class EffectEstimate(BaseModel):
    """A numerical estimate reported by the provider."""

    model_config = _CONTRACT_CONFIG

    name: str = Field(min_length=1)
    value: float
    unit: str | None = None


class StatisticalEvidence(BaseModel):
    model_config = _CONTRACT_CONFIG

    method: str = Field(min_length=1)
    sample_size: int | None = Field(default=None, ge=1)
    estimate: EffectEstimate | None = None


class AnalyticalFinding(BaseModel):
    model_config = _CONTRACT_CONFIG

    factor: str = Field(min_length=1)
    outcome: str = Field(min_length=1)
    lag_days: int = Field(ge=0)
    evidence: StatisticalEvidence
    limitations: list[str] = Field(default_factory=list)


class AnalyticsResult(BaseModel):
    model_config = _CONTRACT_CONFIG

    user_id: str = Field(min_length=1)
    source: Literal["mock", "engine"]
    findings: list[AnalyticalFinding]
    limitations: list[str] = Field(default_factory=list)


class AnalyticsProvider(Protocol):
    """A statistics provider for one profile at a time."""

    def analyze(self, request: AnalyticsRequest) -> AnalyticsResult:
        """Return findings and reported evidence for the requested profile."""
        ...
