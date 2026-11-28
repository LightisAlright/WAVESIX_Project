from datetime import date

import pytest
from openpyxl import Workbook

from app.db.ingestion import historical_logs, import_workbook


def workbook(path, logs):
    book = Workbook()
    users = book.active
    users.title = "Users"
    users.append(["User ID"])
    for user in ["U01", "U02"]:
        users.append([user])
    sheet = book.create_sheet("Daily_Logs")
    sheet.append(["Log ID", "User ID", "Date", "Steps", "Mood"])
    for row in logs:
        sheet.append(row)
    book.save(path)
    book.close()


def test_import_and_reimport(tmp_path):
    path, db = tmp_path / "sample.xlsx", tmp_path / "test.db"
    workbook(path, [
        ["L2", "U01", date(2026, 8, 3), 10, 2],
        ["L1", "U01", date(2026, 8, 1), 0, None],
        ["L3", "U02", date(2026, 8, 1), None, 4],
    ])
    import_workbook(path, db)
    import_workbook(path, db)
    assert historical_logs(db, "U01") == {"user_id": "U01", "logs": [
        {"date": "2026-08-01", "measurements": {"Steps": 0, "Mood": None}},
        {"date": "2026-08-03", "measurements": {"Steps": 10, "Mood": 2}},
    ]}
    assert len(historical_logs(db, "U02")["logs"]) == 1
    with pytest.raises(KeyError):
        historical_logs(db, "unknown")


@pytest.mark.parametrize("invalid", [
    ["L3", "unknown", "2026-08-03", 0, 2],
    ["L3", None, "2026-08-03", 0, 2],
    ["L1", "U02", "2026-08-03", 0, 2],
    ["L3", "U01", "2026-08-01", 0, 2],
    ["L3", "U02", "bad date", 0, 2],
])
def test_bad_batch_rolls_back(tmp_path, invalid):
    path, db = tmp_path / "sample.xlsx", tmp_path / "test.db"
    workbook(path, [["L1", "U01", "2026-08-01", 0, 2]])
    import_workbook(path, db)
    workbook(path, [["L2", "U02", "2026-08-02", 12, 4], invalid])
    with pytest.raises(ValueError):
        import_workbook(path, db)
    assert historical_logs(db, "U02")["logs"] == []
    assert len(historical_logs(db, "U01")["logs"]) == 1
