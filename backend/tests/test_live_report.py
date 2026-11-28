import sqlite3
from contextlib import closing

from app.db.log_writes import save_log
from app.services.live_report import live_report


def test_report_cache_follows_committed_analysis_inputs(tmp_path):
    path = tmp_path / "wellbeing.sqlite3"
    with closing(sqlite3.connect(path)) as writer, closing(sqlite3.connect(path)) as reader:
        with writer:
            writer.execute("CREATE TABLE users (user_id TEXT PRIMARY KEY, profile TEXT NOT NULL)")
            writer.executemany("INSERT INTO users VALUES (?, '{}')", [("U01",), ("U02",)])
            writer.execute("""CREATE TABLE daily_logs (
                user_id TEXT, date TEXT, log_id TEXT UNIQUE, measurements TEXT,
                PRIMARY KEY (user_id, date)
            )""")
        assert live_report(reader, "U01") is None
        save_log(writer, "U01", "2026-11-28", {"Self: mood (1-5)": 4})
        first = live_report(reader, "U01")
        assert first.for_profile("U01").patterns == []
        assert live_report(reader, "U01") is first
        save_log(writer, "U01", "2026-11-28", {"Self: note": "private note"})
        assert live_report(reader, "U01") is first
        save_log(writer, "U01", "2026-11-28", {"Self: mood (1-5)": 5})
        assert live_report(reader, "U01") is not first
        assert live_report(reader, "U02") is None
