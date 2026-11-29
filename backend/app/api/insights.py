"""Discover endpoints for bundled and current wellbeing insights."""

from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Response
from starlette.concurrency import run_in_threadpool
from pydantic import BaseModel, Field, ValidationError, model_serializer

from ..db.experiments import get_experiment
from ..db.user_reads import get_profile
from ..services.engine_report import EngineReport
from ..services.experiment_suggestions import ExperimentSuggestion
from ..services.intelligence import IntelligenceInsight, generate_intelligence
from ..services.live_report import live_report
from .users import database

router = APIRouter(tags=["insights"])
BUNDLED_REPORT = Path(__file__).resolve().parents[3] / "wavesix_insights.json"


class InsightResponse(BaseModel):
    title: str = Field(min_length=1)
    summary: str = Field(min_length=1)
    evidence: str = Field(min_length=1)


class InsightErrorResponse(BaseModel):
    detail: str


class InsightReportResponse(BaseModel):
    user_id: str
    source: Literal["snapshot", "live"]
    report_generated_at: str
    data_sufficiency: Literal["sufficient", "insufficient_evidence"]
    insights: list[IntelligenceInsight]
    limitations: list[str]
    suggestions: list[ExperimentSuggestion] = Field(default_factory=list)

    @model_serializer(mode="wrap")
    def serialize_report(self, handler):
        payload = handler(self)
        if "suggestions" not in self.model_fields_set:
            payload.pop("suggestions", None)
        return payload


INSIGHT_RESPONSES = {
    204: {"description": "Known profile with no insight"},
    404: {"description": "Unknown profile", "model": InsightErrorResponse},
    503: {"description": "Analytics unavailable", "model": InsightErrorResponse},
}
REPORT_RESPONSES = {status: INSIGHT_RESPONSES[status] for status in (404, 503)}


@lru_cache(maxsize=1)
def bundled_report() -> EngineReport:
    return EngineReport.from_json_file(BUNDLED_REPORT)


async def _live_report(db, user_id: str) -> EngineReport | None:
    try:
        return await run_in_threadpool(live_report, db, user_id)
    except KeyError as exc:
        raise HTTPException(404, "Unknown profile") from exc
    except (ImportError, OSError, ValidationError) as exc:
        raise HTTPException(503, "Analytics unavailable") from exc


@router.get(
    "/users/{user_id}/insight-report",
    response_model=InsightReportResponse, responses=REPORT_RESPONSES,
)
async def snapshot_insights(
    user_id: str, response: Response, include_suggestions: bool = False, db=Depends(database),
) -> InsightReportResponse:
    response.headers["Cache-Control"] = "no-store"
    if get_profile(db, user_id) is None:
        raise HTTPException(404, "Unknown profile")
    try:
        report = await run_in_threadpool(bundled_report)
    except (OSError, ValidationError) as exc:
        raise HTTPException(503, "Bundled insight report unavailable") from exc
    return await _profile_report(user_id, report, "snapshot", db, include_suggestions)


@router.post(
    "/users/{user_id}/insight-report/refresh",
    response_model=InsightReportResponse, responses=REPORT_RESPONSES,
)
async def refresh_insights(
    user_id: str, response: Response, include_suggestions: bool = False, db=Depends(database),
) -> InsightReportResponse:
    response.headers["Cache-Control"] = "no-store"
    return await _profile_report(user_id, await _live_report(db, user_id), "live", db, include_suggestions)


async def _profile_report(
    user_id: str, report: EngineReport | None, source: Literal["snapshot", "live"],
    db, include_suggestions: bool,
) -> InsightReportResponse:
    if report is not None:
        try:
            hide_suggestions = not include_suggestions or get_experiment(db, user_id) is not None
            result = await generate_intelligence(user_id, report, has_active_experiment=hide_suggestions)
        except KeyError:
            if source == "live":
                raise HTTPException(503, "Live insight report is missing this profile") from None
        else:
            return InsightReportResponse(
                user_id=user_id, source=source, report_generated_at=result.report_generated_at,
                data_sufficiency=result.data_sufficiency, insights=result.insights,
                limitations=result.limitations,
                **({"suggestions": result.suggestions} if include_suggestions else {}),
            )
    return InsightReportResponse(
        user_id=user_id, source=source,
        report_generated_at=(
            report.meta.generated_at if report is not None else datetime.now(timezone.utc).isoformat()
        ),
        data_sufficiency="insufficient_evidence", insights=[],
        limitations=["No published insight is available for this profile."],
        **({"suggestions": []} if include_suggestions else {}),
    )


@router.post(
    "/users/{user_id}/insight/refresh",
    response_model=InsightResponse,
    responses=INSIGHT_RESPONSES,
)
@router.get(
    "/users/{user_id}/insight",
    response_model=InsightResponse,
    responses=INSIGHT_RESPONSES,
)
async def get_insight(user_id: str, db=Depends(database)) -> InsightResponse | Response:
    """Return the first published insight from the latest committed logs."""
    report = await _live_report(db, user_id)
    if report is None:
        return Response(status_code=204)

    result = await generate_intelligence(user_id, report)
    if not result.insights:
        return Response(status_code=204)
    return InsightResponse(**result.insights[0].to_card())
