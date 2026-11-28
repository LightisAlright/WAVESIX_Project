"""Discover endpoints for the fictional demo profiles."""

from fastapi import APIRouter, HTTPException, Response
from pydantic import BaseModel, Field

router = APIRouter(tags=["insights"])
DEMO_PROFILE_IDS = frozenset(f"U{number:02d}" for number in range(1, 21))


class InsightResponse(BaseModel):
    title: str = Field(min_length=1)
    summary: str = Field(min_length=1)
    evidence: str = Field(min_length=1)


class InsightErrorResponse(BaseModel):
    detail: str


DEMO_RESPONSES = {
    204: {"description": "Known profile with no insight"},
    404: {"description": "Unknown demo profile", "model": InsightErrorResponse},
}


@router.post(
    "/users/{user_id}/insight/refresh",
    response_model=InsightResponse,
    responses=DEMO_RESPONSES,
)
@router.get(
    "/users/{user_id}/insight",
    response_model=InsightResponse,
    responses=DEMO_RESPONSES,
)
def get_insight(user_id: str) -> InsightResponse | Response:
    """Return the example card for the selected demo profile."""
    if user_id not in DEMO_PROFILE_IDS:
        raise HTTPException(status_code=404, detail="Unknown demo profile")

    if user_id != "U06":
        return Response(status_code=204)

    return InsightResponse(
        title="Demo insight: time outdoors and same-day mood",
        summary="Example comparison of mood on days with more or less time outdoors.",
        evidence="Synthetic example for integration testing. No analysis was run.",
    )
