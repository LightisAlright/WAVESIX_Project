import sqlite3
from contextlib import closing

import pytest

from app.db import experiments


def test_experiment_lifecycle_persists_and_is_scoped_to_profile(tmp_path):
    path = tmp_path / "logs.db"
    with closing(sqlite3.connect(path)) as db:
        with db:
            db.execute("CREATE TABLE users (user_id TEXT PRIMARY KEY, profile TEXT NOT NULL)")
            db.executemany("INSERT INTO users VALUES (?, '{}')", [("U01",), ("U02",)])
        assert experiments.get_experiment(db, "U01") is None
        with pytest.raises(KeyError):
            experiments.start_experiment(db, "unknown", "Walk", "Go outside")

        first = experiments.start_experiment(db, "U01", "Walk", "Go outside")
        identifier = first["id"]
        assert experiments.start_experiment(db, "U01", "Walk", "Go outside") == first
        with pytest.raises(experiments.ExperimentConflict):
            experiments.start_experiment(db, "U01", "Read", "Read a book")
        assert experiments.get_experiment(db, "U02", identifier) is None

        experiments.save_checkin(db, "U01", identifier, 0, {"did": "No", "mood": 2})
        revised = experiments.save_checkin(db, "U01", identifier, 0, {"did": "Yes", "mood": 4})
        assert revised["days"] == {"0": {"did": "Yes", "mood": 4}}
        closed = experiments.update_status(db, "U01", identifier, "completed")
        assert experiments.update_status(db, "U01", identifier, "completed") == closed
        with pytest.raises(experiments.ExperimentConflict):
            experiments.save_checkin(db, "U01", identifier, 6, {"did": "Yes", "mood": 5})
        assert experiments.get_experiment(db, "U01") is None
        assert experiments.start_experiment(db, "U01", "Read", "Read a book")["id"] != identifier

    with closing(sqlite3.connect(path)) as reopened:
        assert experiments.get_experiment(reopened, "U01", identifier) == closed
