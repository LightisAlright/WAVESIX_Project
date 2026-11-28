"""Internal handoff between historical logs and a statistics provider."""

from datetime import date
from typing import Annotated, Literal, Protocol, Self

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, model_validator

Measurement = int | float | str | bool | None
_CONTRACT_CONFIG = ConfigDict(strict=True, extra="forbid", allow_inf_nan=False)


def _require_identifier(value: str) -> str:
    if not value.strip():
        raise ValueError("Identifier must contain a non-whitespace character")
    return value


Identifier = Annotated[str, AfterValidator(_require_identifier)]


class HistoricalLog(BaseModel):
    """Named measurements for a profile's local calendar date."""

    model_config = _CONTRACT_CONFIG

    date: date
    measurements: dict[Identifier, Measurement]


class AnalyticsRequest(BaseModel):
    model_config = _CONTRACT_CONFIG

    user_id: Identifier
    logs: list[HistoricalLog]

    @model_validator(mode="after")
    def validate_unique_dates(self) -> Self:
        seen: set[date] = set()
        for log in self.logs:
            if log.date in seen:
                raise ValueError(f"Duplicate log date: {log.date.isoformat()}")
            seen.add(log.date)
        return self


class EffectEstimate(BaseModel):
    """A numerical estimate reported by the provider."""

    model_config = _CONTRACT_CONFIG

    name: Identifier
    value: float
    unit: str | None = None


class StatisticalEvidence(BaseModel):
    model_config = _CONTRACT_CONFIG

    method: Identifier
    sample_size: int | None = Field(default=None, ge=1)
    estimate: EffectEstimate | None = None


class AnalyticalFinding(BaseModel):
    model_config = _CONTRACT_CONFIG

    factor: Identifier
    outcome: Identifier
    lag_days: int = Field(ge=0)
    evidence: StatisticalEvidence
    limitations: list[str] = Field(default_factory=list)


class AnalyticsResult(BaseModel):
    model_config = _CONTRACT_CONFIG

    user_id: Identifier
    source: Literal["mock", "engine"]
    findings: list[AnalyticalFinding]
    limitations: list[str] = Field(default_factory=list)


class AnalyticsProvider(Protocol):
    """A statistics provider for one profile at a time."""

    def analyze(self, request: AnalyticsRequest) -> AnalyticsResult:
        """Return findings and reported evidence for the requested profile."""
        ...
