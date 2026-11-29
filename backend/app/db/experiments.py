"""Store seven-day experiments in the existing wellbeing database."""

import json
from uuid import uuid4

from .user_reads import get_profile


class ExperimentConflict(Exception):
    """The requested change conflicts with the experiment's current state."""


def require_user(db, user_id):
    if get_profile(db, user_id) is None:
        raise KeyError(user_id)


def _find(db, user_id, experiment_id=None):
    if db.execute("SELECT 1 FROM sqlite_schema WHERE name='experiments' AND type='table'").fetchone() is None:
        return None
    condition, params = (
        ("status='active'", (user_id,)) if experiment_id is None
        else ("id=?", (user_id, experiment_id))
    )
    row = db.execute(
        "SELECT id, title, action, status, days FROM experiments WHERE user_id=? AND " + condition,
        params,
    ).fetchone()
    if row is None:
        return None
    identifier, title, action, status, days = row
    entries = json.loads(days)
    settings = entries.pop("_settings", {})
    return {"id": identifier, "title": title, "action": action, "status": status, "days": entries, **settings}


def get_experiment(db, user_id, experiment_id=None):
    require_user(db, user_id)
    return _find(db, user_id, experiment_id)


def start_experiment(db, user_id, title, action, *, measure=None, start_date=None):
    with db:
        db.execute("BEGIN IMMEDIATE")
        require_user(db, user_id)
        db.execute("""
            CREATE TABLE IF NOT EXISTS experiments (
                id TEXT PRIMARY KEY,
                user_id TEXT NOT NULL REFERENCES users(user_id),
                title TEXT NOT NULL,
                action TEXT NOT NULL,
                status TEXT NOT NULL CHECK (status IN ('active', 'completed', 'stopped')),
                days TEXT NOT NULL
            )
        """)
        db.execute("""
            CREATE UNIQUE INDEX IF NOT EXISTS one_active_experiment_per_user
            ON experiments(user_id) WHERE status='active'
        """)
        active = _find(db, user_id)
        if active:
            if (active["title"], active["action"], active.get("measure"), active.get("start_date")) == (
                title, action, measure, start_date,
            ):
                return active
            raise ExperimentConflict("Finish or stop the active experiment before starting another")
        experiment_id = uuid4().hex
        db.execute("""
            INSERT INTO experiments (id, user_id, title, action, status, days)
            VALUES (?, ?, ?, ?, 'active', ?)
        """, (experiment_id, user_id, title, action, _encode_days({}, measure, start_date)))
        return _find(db, user_id, experiment_id)


def _require_experiment(db, user_id, experiment_id):
    result = _find(db, user_id, experiment_id)
    if result is None:
        raise KeyError(experiment_id)
    return result


def _encode_days(days, measure, start_date):
    settings = {key: value for key, value in {"measure": measure, "start_date": start_date}.items()
                if value is not None}
    return json.dumps({**days, "_settings": settings} if settings else days)


def save_checkin(db, user_id, experiment_id, day, checkin):
    with db:
        db.execute("BEGIN IMMEDIATE")
        experiment = _require_experiment(db, user_id, experiment_id)
        if experiment["status"] != "active":
            raise ExperimentConflict("Check-ins can only change on an active experiment")
        experiment["days"][str(day)] = checkin
        db.execute(
            "UPDATE experiments SET days=? WHERE user_id=? AND id=?",
            (_encode_days(experiment["days"], experiment.get("measure"), experiment.get("start_date")),
             user_id, experiment_id),
        )
        return experiment


def update_status(db, user_id, experiment_id, status):
    with db:
        db.execute("BEGIN IMMEDIATE")
        experiment = _require_experiment(db, user_id, experiment_id)
        if experiment["status"] == status:
            return experiment
        if experiment["status"] != "active":
            raise ExperimentConflict("This experiment is already closed")
        db.execute(
            "UPDATE experiments SET status=? WHERE user_id=? AND id=?",
            (status, user_id, experiment_id),
        )
        experiment["status"] = status
        return experiment
