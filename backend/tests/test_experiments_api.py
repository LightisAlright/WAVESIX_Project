import sqlite3
from contextlib import closing

from fastapi.testclient import TestClient

from app.main import app


def test_experiment_routes(tmp_path, monkeypatch):
    db_path = tmp_path / "logs.db"
    monkeypatch.setenv("WAVESIX_DB_PATH", str(db_path))
    with closing(sqlite3.connect(db_path)) as db, db:
        db.execute("CREATE TABLE users (user_id TEXT PRIMARY KEY, profile TEXT NOT NULL)")
        db.executemany("INSERT INTO users VALUES (?, '{}')", [("U01",), ("U02",)])

    prefix = "/users/U01/experiments"
    with TestClient(app) as client:
        assert client.get(f"{prefix}/active").status_code == 204
        created = client.post(prefix, json={"title": "Go outside", "action": "Walk for 10 minutes"})
        assert created.status_code == 200
        experiment = created.json()
        path = f"{prefix}/{experiment['id']}"
        assert client.get(f"{prefix}/active").json() == experiment
        assert client.get(path.replace("U01", "U02")).status_code == 404
        assert client.put(f"{path}/check-ins/7", json={"did": "Yes", "mood": 5}).status_code == 422
        day = f"{path}/check-ins/0"
        assert client.put(day, json={"did": "Yes", "mood": True}).status_code == 422
        assert client.put(day, json={"did": "Yes", "mood": 5}).json()["days"] == {
            "0": {"did": "Yes", "mood": 5},
        }
        assert client.patch(path, json={"status": "stopped"}).json()["status"] == "stopped"
        assert client.get(f"{prefix}/active").status_code == 204
        assert client.put(day, json={"did": "No", "mood": 3}).status_code == 409

        settings = {"measure": 21, "start_date": "2026-08-05"}
        form = {"title": "Try something new", "action": "Walk for 10 minutes", **settings}
        created = client.post(prefix, json=form).json()
        assert {key: created[key] for key in settings} == settings
        assert client.post(prefix, json=form).json() == created
        day = f"{prefix}/{created['id']}/check-ins/0"
        saved = client.put(day, json={"did": "Yes", "mood": 4}).json()
        assert client.get(f"{prefix}/active").json() == saved
        assert {key: saved[key] for key in settings} == settings
        assert saved["days"] == {"0": {"did": "Yes", "mood": 4}}
