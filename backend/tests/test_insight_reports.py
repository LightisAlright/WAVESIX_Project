import json
from datetime import date

import pytest
from fastapi.testclient import TestClient

from app.api import insights
from app.db.ingestion import import_workbook
from app.main import app


@pytest.fixture
def client(tmp_path, monkeypatch):
    path = tmp_path / "fictional.sqlite3"
    import_workbook(insights.BUNDLED_REPORT.with_name("WAVESIX - Dataset.xlsx"), path)
    monkeypatch.setenv("WAVESIX_DB_PATH", str(path))
    with TestClient(app) as test_client:
        yield test_client


def test_snapshot_is_scoped_and_preserves_chart_without_running_engine(client, monkeypatch):
    def unexpected(*args):
        pytest.fail("Snapshot must not run the engine")

    monkeypatch.setattr(insights, "live_report", unexpected)
    response = client.get("/users/U07/insight-report")
    assert response.status_code == 200
    assert response.headers["Cache-Control"] == "no-store"
    result = response.json()
    snapshot = insights.bundled_report()
    assert result["user_id"] == "U07"
    assert result["source"] == "snapshot"
    assert result["report_generated_at"] == snapshot.meta.generated_at
    assert set(result) == {
        "user_id", "source", "report_generated_at", "data_sufficiency", "insights", "limitations"
    }
    for insight, pattern in zip(result["insights"], snapshot.for_profile("U07").patterns, strict=True):
        assert insight["engine_metadata"]["chart"] == pattern.chart.model_dump(mode="json")
        assert insight["chart"]["points"][0]["sample_size"] == pattern.chart.groups[0].days
    assert result["insights"]
    empty = client.get("/users/U01/insight-report")
    assert empty.status_code == 200 and empty.json()["insights"] == []
    assert empty.json()["data_sufficiency"] == "insufficient_evidence"
    assert client.get("/users/U99/insight-report").status_code == 404


def test_refresh_uses_saved_sqlite_logs_and_matches_snapshot_schema(client, monkeypatch):
    snapshot = insights.bundled_report()
    day = date.today().isoformat()
    update = client.patch(f"/users/U07/logs/{day}", json={"measurements": {"Self: mood (1-5)": 5}})
    assert update.status_code == 200

    def build(db, user_id):
        assert user_id == "U07"
        row, = db.execute(
            "SELECT measurements FROM daily_logs WHERE user_id = ? AND date = ?", (user_id, day)
        ).fetchone()
        assert json.loads(row)["Self: mood (1-5)"] == 5
        return snapshot

    monkeypatch.setattr(insights, "live_report", build)
    response = client.post("/users/U07/insight-report/refresh")
    assert response.status_code == 200
    assert response.json() == {**client.get("/users/U07/insight-report").json(), "source": "live"}


def test_empty_live_analysis_returns_report_shape(client, monkeypatch):
    monkeypatch.setattr(insights, "live_report", lambda db, user_id: None)
    response = client.post("/users/U01/insight-report/refresh")
    assert response.status_code == 200
    assert response.json()["source"] == "live"
    assert response.json()["data_sufficiency"] == "insufficient_evidence"
    assert response.json()["insights"] == []


def test_report_endpoints_surface_unavailable_sources(client, monkeypatch):
    def missing(*args):
        raise FileNotFoundError

    monkeypatch.setattr(insights, "bundled_report", missing)
    monkeypatch.setattr(insights, "live_report", missing)
    assert client.get("/users/U07/insight-report").status_code == 503
    assert client.post("/users/U07/insight-report/refresh").status_code == 503


def test_opt_in_suggestions_reuse_report_evidence_and_hide_during_experiment(client):
    path = "/users/U07/insight-report"
    plain = client.get(path).json()
    enriched = client.get(path, params={"include_suggestions": True}).json()
    suggestions = enriched.pop("suggestions")
    assert enriched == plain
    assert suggestions
    by_id = {insight["insight_id"]: insight for insight in enriched["insights"]}
    for suggestion in suggestions:
        insight = by_id[suggestion["insight_id"]]
        assert suggestion["evidence"] == insight["evidence"]
        assert suggestion["confidence"] == insight["confidence"]

    started = client.post("/users/U07/experiments", json={
        "title": suggestions[0]["title"], "action": suggestions[0]["action"], "observation_only": True,
    })
    assert started.status_code == 200
    experiment = started.json()
    assert experiment["observation_only"] is True
    assert client.get(path, params={"include_suggestions": True}).json()["suggestions"] == []
    check_in = f"/users/U07/experiments/{experiment['id']}/check-ins/0"
    assert client.put(check_in, json={"did": "Yes", "mood": 4}).status_code == 422
    saved = client.put(check_in, json={"did": "No"}).json()
    assert saved["days"] == {"0": {"did": "No"}}
    assert client.get("/users/U07/experiments/active").json() == saved
