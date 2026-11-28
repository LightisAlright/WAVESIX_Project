import sqlite3
from contextlib import closing

import pytest
from openpyxl import Workbook

from app.db.ingestion import import_workbook
from app.db.log_writes import save_log
from app.db.user_reads import log_rows


def test_create_edit_and_reopen(tmp_path):
    book = Workbook()
    users = book.active
    users.title = "Users"
    users.append(["User ID"])
    users.append(["U01"])
    logs = book.create_sheet("Daily_Logs")
    logs.append(["Log ID", "User ID", "Date", "Movement: steps"])
    logs.append(["L1", "U01", "2026-11-27", 12])
    workbook = tmp_path / "logs.xlsx"
    book.save(workbook)
    book.close()

    database = tmp_path / "logs.sqlite3"
    import_workbook(workbook, database)
    mood = "Self: mood (1-5)"
    steps = "Movement: steps"
    with closing(sqlite3.connect(database)) as db:
        imported = save_log(db, "U01", "2026-11-27", {mood: 4})
        assert imported[0] == "L1"
        assert imported[11] == 12
        created = save_log(db, "U01", "2026-11-28", {steps: 0, mood: 5})
        edited = save_log(db, "U01", "2026-11-28", {mood: None})
        assert (edited[0], edited[3], edited[11], edited[20]) == (created[0], 1, 0, None)
        with pytest.raises(ValueError):
            save_log(db, "U01", "2026-11-28", {mood: 6})
        with pytest.raises(KeyError):
            save_log(db, "U02", "2026-11-28", {mood: 4})

    with closing(sqlite3.connect(database)) as reopened:
        assert log_rows(reopened, "U01", None, None) == [imported, edited]


def test_simulated_watch_preserves_manual_values_and_deduplicates(tmp_path):
    from app.db.log_writes import sync_watch, watch_status

    book = Workbook()
    book.active.title = "Users"
    book.active.append(["User ID"])
    book.active.append(["U01"])
    logs = book.create_sheet("Daily_Logs")
    logs.append(["Log ID", "User ID", "Date"])
    workbook = tmp_path / "logs.xlsx"
    book.save(workbook)
    book.close()
    path = tmp_path / "logs.sqlite3"
    import_workbook(workbook, path)
    day = "2026-11-28"
    with closing(sqlite3.connect(path)) as db:
        first = sync_watch(db, "U01", day)
        assert first["log"][11] == 8426
        assert first["log"][4:6] == ["7 to 8 hours", None]
        assert first["steps_source"] == first["sleep_source"] == "simulated_apple_watch"
        assert first["sleep_minutes"] == 462
        assert sync_watch(db, "U01", day) == first
        edited = save_log(db, "U01", day, {
            "Movement: steps": 0, "Sleep: duration": "6 to 7 hours", "Sleep: quality": "Good",
        })
        assert sync_watch(db, "U01", day)["log"] == edited

    with closing(sqlite3.connect(path)) as reopened:
        assert log_rows(reopened, "U01", None, None) == [edited]
        assert watch_status(reopened, "U01", day) == {
            "log": edited, "steps_source": "manual", "sleep_source": "manual", "sleep_minutes": None,
        }
