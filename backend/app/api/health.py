"""Process liveness endpoint."""

from typing import Literal

from fastapi import APIRouter
from pydantic import BaseModel

router = APIRouter()


class HealthResponse(BaseModel):
    status: Literal["ok"]


@router.get("/health", tags=["health"])
def health() -> HealthResponse:
    """Confirm that the API can serve requests."""
    return HealthResponse(status="ok")
