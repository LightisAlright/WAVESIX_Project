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
    observation_only = entries.pop("_observation_only", False)
    result = {"id": identifier, "title": title, "action": action, "status": status, "days": entries}
    if observation_only:
        result["observation_only"] = True
    return result


def get_experiment(db, user_id, experiment_id=None):
    require_user(db, user_id)
    return _find(db, user_id, experiment_id)


def start_experiment(db, user_id, title, action, observation_only=False):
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
            if (active["title"], active["action"], active.get("observation_only", False)) == (
                title, action, observation_only,
            ):
                return active
            raise ExperimentConflict("Finish or stop the active experiment before starting another")
        experiment_id = uuid4().hex
        db.execute("""
            INSERT INTO experiments (id, user_id, title, action, status, days)
            VALUES (?, ?, ?, ?, 'active', ?)
        """, (experiment_id, user_id, title, action,
              json.dumps({"_observation_only": True} if observation_only else {})))
        return _find(db, user_id, experiment_id)


def _require_experiment(db, user_id, experiment_id):
    result = _find(db, user_id, experiment_id)
    if result is None:
        raise KeyError(experiment_id)
    return result


def save_checkin(db, user_id, experiment_id, day, checkin):
    with db:
        db.execute("BEGIN IMMEDIATE")
        experiment = _require_experiment(db, user_id, experiment_id)
        if experiment["status"] != "active":
            raise ExperimentConflict("Check-ins can only change on an active experiment")
        observation_only = experiment.get("observation_only", False)
        if observation_only and checkin.get("mood") is not None:
            raise ValueError("Observation check-ins record only whether the measures were logged")
        if not observation_only and checkin.get("mood") is None:
            raise ValueError("Activity check-ins require a mood rating")
        experiment["days"][str(day)] = checkin
        entries = dict(experiment["days"])
        if observation_only:
            entries["_observation_only"] = True
        db.execute(
            "UPDATE experiments SET days=? WHERE user_id=? AND id=?",
            (json.dumps(entries), user_id, experiment_id),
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
