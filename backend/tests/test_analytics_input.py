from contextlib import closing
from datetime import date
import sqlite3

import pytest

from app.db.analytics_input import load_analytics_request
from app.db.log_writes import save_log, sync_watch


def test_analytics_request_reads_latest_profile_logs(tmp_path):
    path = tmp_path / "logs.sqlite3"
    with closing(sqlite3.connect(path)) as writer, closing(sqlite3.connect(path)) as reader:
        with writer:
            writer.execute("CREATE TABLE users (user_id TEXT PRIMARY KEY)")
            writer.executemany("INSERT INTO users VALUES (?)", [("U01",), ("U02",)])
            writer.execute(
                """CREATE TABLE daily_logs (
                    user_id TEXT, date TEXT, log_id TEXT UNIQUE, measurements TEXT,
                    PRIMARY KEY (user_id, date)
                )"""
            )
        assert load_analytics_request(reader, "U01").logs == []
        with pytest.raises(KeyError):
            load_analytics_request(reader, "unknown")

        save_log(writer, "U02", "2026-11-27", {"Self: mood (1-5)": 2})
        sync_watch(writer, "U01", "2026-11-28")
        save_log(writer, "U01", "2026-11-26", {
            "Movement: steps": 0,
            "Self: mood (1-5)": None,
            "Self: note": "Private check-in text",
        })
        logs = load_analytics_request(reader, "U01").logs
        assert [log.date for log in logs] == [date(2026, 11, 26), date(2026, 11, 28)]
        assert logs[0].measurements == {"Movement: steps": 0, "Self: mood (1-5)": None}
        assert logs[1].measurements == {"Movement: steps": 8426, "Sleep: duration": "7 to 8 hours"}

        save_log(writer, "U01", "2026-11-26", {"Self: mood (1-5)": 4})
        assert load_analytics_request(reader, "U01").logs[0].measurements["Self: mood (1-5)"] == 4
