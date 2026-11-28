"""Discover endpoints for current wellbeing logs."""

from fastapi import APIRouter, Depends, HTTPException, Response
from starlette.concurrency import run_in_threadpool
from pydantic import BaseModel, Field, ValidationError

from ..services.intelligence import generate_intelligence
from ..services.live_report import live_report
from .users import database

router = APIRouter(tags=["insights"])


class InsightResponse(BaseModel):
    title: str = Field(min_length=1)
    summary: str = Field(min_length=1)
    evidence: str = Field(min_length=1)


class InsightErrorResponse(BaseModel):
    detail: str


INSIGHT_RESPONSES = {
    204: {"description": "Known profile with no insight"},
    404: {"description": "Unknown profile", "model": InsightErrorResponse},
    503: {"description": "Analytics unavailable", "model": InsightErrorResponse},
}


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
    try:
        report = await run_in_threadpool(live_report, db, user_id)
    except KeyError as exc:
        raise HTTPException(404, "Unknown profile") from exc
    except (ImportError, OSError, ValidationError) as exc:
        raise HTTPException(503, "Analytics unavailable") from exc
    if report is None:
        return Response(status_code=204)

    result = await generate_intelligence(user_id, report)
    if not result.insights:
        return Response(status_code=204)
    return InsightResponse(**result.insights[0].to_card())
