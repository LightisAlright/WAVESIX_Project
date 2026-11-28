"""Run the team's V2 batch engine against a consistent SQLite snapshot."""

import json
from functools import lru_cache
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Lock

from openpyxl import Workbook
from openpyxl.cell import WriteOnlyCell

from ..db.analytics_input import ANALYTICS_FIELDS, load_analytics_request
from ..db.user_reads import MEASUREMENTS
from .engine_report import EngineReport

ENGINE_PATH = Path(__file__).resolve().parents[3] / "wavesix_insights_v2.py"
PROFILE_FIELDS = ("Join date", "Age band", "Device", "Main goal", "Usual diet", "Has step counter", "Last log date")
LOG_FIELDS = tuple(key for key in MEASUREMENTS if key in ANALYTICS_FIELDS)
_report_lock = Lock()


def live_report(db, user_id):
    """Return a report for the current snapshot, or None for a profile with no logs."""
    with db:
        db.execute("BEGIN")
        profiles = db.execute("SELECT user_id, profile FROM users ORDER BY user_id").fetchall()
        selected = load_analytics_request(db, user_id)
        if not selected.logs:
            return None
        profile_rows = []
        log_rows = []
        for uid, payload in profiles:
            request = selected if uid == user_id else load_analytics_request(db, uid)
            if not request.logs:
                continue
            profile = json.loads(payload)
            profile["Join date"] = profile.get("Join date") or request.logs[0].date.isoformat()
            profile["Last log date"] = request.logs[-1].date.isoformat()
            profile_rows.append((uid, *(profile.get(key) for key in PROFILE_FIELDS)))
            log_rows.extend(
                (uid, log.date, *(log.measurements.get(key) for key in LOG_FIELDS))
                for log in request.logs
            )
    with _report_lock:
        return _build_report(tuple(profile_rows), tuple(log_rows))


@lru_cache(maxsize=1)
def _engine():
    spec = spec_from_file_location("wavesix_insights_v2", ENGINE_PATH)
    if spec is None or spec.loader is None:
        raise ImportError("WAVESIX V2 engine unavailable")
    engine = module_from_spec(spec)
    spec.loader.exec_module(engine)
    return engine


@lru_cache(maxsize=1)
def _build_report(profiles, logs):
    with TemporaryDirectory(prefix="wavesix-engine-") as scratch:
        path = Path(scratch) / "live-logs.xlsx"
        workbook = Workbook(write_only=True)
        users = workbook.create_sheet("Users")
        users.append(("User ID", *PROFILE_FIELDS))
        for row in profiles:
            _append_data_row(users, row)
        days = workbook.create_sheet("Daily_Logs")
        days.append(("User ID", "Date", *LOG_FIELDS))
        for row in logs:
            _append_data_row(days, row)
        workbook.save(path)
        workbook.close()
        return EngineReport.model_validate(_engine().build(str(path)))


def _append_data_row(sheet, row):
    cells = []
    for value in row:
        cell = WriteOnlyCell(sheet, value=value)
        if isinstance(value, str):
            cell.data_type = "s"
        cells.append(cell)
    sheet.append(cells)
