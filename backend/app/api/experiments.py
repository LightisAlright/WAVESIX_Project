"""Personal experiment endpoints for the seven-day V8 tracker."""

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Path, Response
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from ..db import experiments
from .users import database, writable_database

router = APIRouter(prefix="/users/{user_id}/experiments", tags=["experiments"])


class StartExperiment(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
    action: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]


    observation_only: bool = Field(default=False, strict=True)


class CheckIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    did: Literal["Yes", "No"]
    mood: int | None = Field(default=None, strict=True, ge=1, le=5)


class StatusEdit(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: Literal["completed", "stopped"]


class ExperimentResponse(BaseModel):
    id: str
    title: str
    action: str
    status: Literal["active", "completed", "stopped"]
    days: dict[str, CheckIn]
    observation_only: bool = False


def _run(operation, *args):
    try:
        return operation(*args)
    except KeyError as exc:
        raise HTTPException(404, "Unknown user or experiment") from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    except experiments.ExperimentConflict as exc:
        raise HTTPException(409, str(exc)) from exc


@router.post("", response_model=ExperimentResponse, response_model_exclude_unset=True)
def start(user_id: str, form: StartExperiment, db=Depends(writable_database)):
    return _run(experiments.start_experiment, db, user_id, form.title, form.action, form.observation_only)


@router.get("/active", response_model=ExperimentResponse, response_model_exclude_unset=True, responses={204: {"description": "No active experiment"}})
def active(user_id: str, db=Depends(database)):
    result = _run(experiments.get_experiment, db, user_id)
    return result if result is not None else Response(status_code=204)


@router.get("/{experiment_id}", response_model=ExperimentResponse, response_model_exclude_unset=True)
def detail(user_id: str, experiment_id: str, db=Depends(database)):
    result = _run(experiments.get_experiment, db, user_id, experiment_id)
    if result is None:
        raise HTTPException(404, "Unknown experiment")
    return result


@router.put("/{experiment_id}/check-ins/{day}", response_model=ExperimentResponse, response_model_exclude_unset=True)
def check_in(
    user_id: str, experiment_id: str, day: Annotated[int, Path(ge=0, le=6)],
    form: CheckIn, db=Depends(writable_database),
):
    return _run(experiments.save_checkin, db, user_id, experiment_id, day, form.model_dump(exclude_none=True))


@router.patch("/{experiment_id}", response_model=ExperimentResponse, response_model_exclude_unset=True)
def status(user_id: str, experiment_id: str, form: StatusEdit, db=Depends(writable_database)):
    return _run(experiments.update_status, db, user_id, experiment_id, form.status)
