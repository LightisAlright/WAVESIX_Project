"""User, timeline and Home endpoints."""
import os
import sqlite3
from contextlib import closing
from datetime import date
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict

from ..db.log_writes import save_log, sync_watch, watch_status

from ..db.user_reads import get_profile, log_rows, profile

router = APIRouter(prefix="/users", tags=["users"])


def open_database(mode):
    path = Path(os.environ.get("WAVESIX_DB_PATH", "wavesix.sqlite3")).resolve()
    try:
        with closing(sqlite3.connect(path.as_uri() + f"?mode={mode}", uri=True, check_same_thread=False)) as db:
            yield db
    except sqlite3.OperationalError as exc:
        raise HTTPException(503, "Wellbeing database unavailable") from exc


def database():
    yield from open_database("ro")


def writable_database():
    yield from open_database("rw")


class DailyLogEdit(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    measurements: dict[str, str | int | float | None]


@router.patch("/{user_id}/logs/{day}")
def edit_log(user_id: str, day: date, edit: DailyLogEdit, db=Depends(writable_database)):
    try:
        return save_log(db, user_id, day.isoformat(), edit.measurements)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    except KeyError as exc:
        raise HTTPException(404, "Unknown user") from exc


@router.get("")
def users(db=Depends(database)):
    return [profile(uid, data) for uid, data in db.execute("SELECT user_id, profile FROM users ORDER BY user_id")]


@router.get("/{user_id}")
def user(user_id: str, db=Depends(database)):
    data = get_profile(db, user_id)
    if data is None:
        raise HTTPException(404, "Unknown user")
    return data


@router.get("/{user_id}/logs")
def logs(user_id: str, start: date | None = None, end: date | None = None, db=Depends(database)):
    user(user_id, db)
    if start and end and start > end:
        raise HTTPException(422, "start must be on or before end")
    return log_rows(db, user_id, start, end)


@router.get("/{user_id}/home")
def home(user_id: str, db=Depends(database)):
    person = user(user_id, db)
    count, latest = db.execute(
        "SELECT COUNT(*), MAX(date) FROM daily_logs WHERE user_id=?", (user_id,)
    ).fetchone()
    return {"user": person, "logged_days": count, "last_log_date": latest}


@router.post("/{user_id}/wearables/apple-watch/{day}/sync")
def sync_apple_watch(user_id: str, day: date, db=Depends(writable_database)):
    try:
        return sync_watch(db, user_id, day.isoformat())
    except KeyError as exc:
        raise HTTPException(404, "Unknown user") from exc


@router.get("/{user_id}/wearables/apple-watch/{day}")
def apple_watch_status(user_id: str, day: date, db=Depends(database)):
    user(user_id, db)
    result = watch_status(db, user_id, day.isoformat())
    if result is None:
        raise HTTPException(404, "No log for this date")
    return result
