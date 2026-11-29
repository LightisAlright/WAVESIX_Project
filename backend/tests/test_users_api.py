from fastapi.testclient import TestClient
from openpyxl import Workbook

from app.db.ingestion import import_workbook
from app.main import app


def test_user_reads(tmp_path, monkeypatch):
    path = tmp_path / "logs.db"
    monkeypatch.setenv("WAVESIX_DB_PATH", str(path))
    client = TestClient(app)
    assert client.get("/users").status_code == 503
    book = Workbook()
    users = book.active
    users.title = "Users"
    users.append(["User ID", "Main goal"])
    users.append(["U01", "Sleep"])
    users.append(["U02", "Energy"])
    logs = book.create_sheet("Daily_Logs")
    logs.append(["Log ID", "User ID", "Date", "Movement: steps"])
    logs.append(["L1", "U01", "2026-08-01", 0])
    logs.append(["L2", "U01", "2026-08-02", 2])
    book.save(tmp_path / "data.xlsx")
    import_workbook(tmp_path / "data.xlsx", path)
    person = {"id": "U01", "goal": "Sleep"}
    assert client.get("/users").json() == [person, {"id": "U02", "goal": "Energy"}]
    assert client.get("/users/U01").json() == person
    assert client.get("/users/U01/home").json() == {
        "user": person, "logged_days": 2, "last_log_date": "2026-08-02"}
    assert client.get("/users/U02/home").json()["last_log_date"] is None
    assert client.get("/users/U02/logs").json() == []
    rows = client.get("/users/U01/logs?start=2026-08-01&end=2026-08-01").json()
    assert len(rows) == 1 and len(rows[0]) == 29
    assert rows[0][:5] == ["L1", "U01", "2026-08-01", None, None]
    assert rows[0][11] == 0
    assert client.get("/users/U01/logs?start=2026-08-05&end=2026-08-01").status_code == 422
    assert client.get("/users/U01/logs?start=x").status_code == 422
    assert client.get("/users/unknown/logs").status_code == 404

    day = "/users/U02/logs/2026-08-04"
    assert client.patch(day, json={"measurements": {"Self: mood (1-5)": True}}).status_code == 422
    response = client.patch(day, json={"measurements": {"Self: mood (1-5)": 5}})
    assert response.status_code == 200
    assert response.json()[20] == 5
    assert client.get("/users/U02/logs").json() == [response.json()]
    assert client.get("/users/U02/home").json()["last_log_date"] == "2026-08-04"

    original = response.json()
    extra = {
        "Nutrition: meal": "Sample penne",
        "Nutrition: estimated kcal": 0,
        "Nutrition: portion g": 150,
        "Weather: source": "Manual",
    }
    updated = client.patch(day, json={"measurements": extra}).json()
    assert updated[:3] == original[:3]
    assert updated[4:29] == original[4:29]
    assert updated[20] == 5
    assert updated[29:34] == ["Sample penne", 0, None, None, 150]
    assert updated[37] == "Manual"
    assert client.get("/users/U02/logs").json() == [updated]
    for field, value in [("Nutrition: estimated kcal", 10001), ("Nutrition: portion g", 0),
                         ("Nutrition: meal", "x" * 101)]:
        assert client.patch(day, json={"measurements": {field: value}}).status_code == 422
    cleared = client.patch(day, json={"measurements": dict.fromkeys(extra)}).json()
    assert cleared == original

    watch = "/users/U02/wearables/apple-watch/2026-08-05"
    assert client.get(watch).status_code == 404
    synced = client.post(f"{watch}/sync")
    assert synced.status_code == 200
    assert client.get(watch).json() == synced.json()
    assert client.post(f"{watch}/sync").json() == synced.json()
    assert client.get("/users/U02/logs?start=2026-08-05").json() == [synced.json()["log"]]
