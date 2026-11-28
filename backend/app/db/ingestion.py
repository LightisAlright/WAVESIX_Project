"""Import a WAVESIX workbook: python -m app.db.ingestion workbook.xlsx logs.sqlite3."""
import argparse
import json
import sqlite3
from contextlib import closing
from datetime import date, datetime

from openpyxl import load_workbook


def rows(sheet, required):
    source = sheet.values
    headers = next(source, ())
    if not required.issubset(headers) or None in headers or len(set(headers)) != len(headers):
        raise ValueError(f"{sheet.title}: invalid or missing headers")
    for number, values in enumerate(source, 2):
        if any(value is not None for value in values):
            yield f"{sheet.title} row {number}", dict(zip(headers, values))


def identifier(row, key, location):
    value = row.pop(key)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{location}: missing or invalid {key}")
    return value.strip()


def calendar_date(value):
    if isinstance(value, datetime):
        value = value.date()
    if isinstance(value, date):
        return value.isoformat()
    return date.fromisoformat(value).isoformat()


def import_workbook(workbook_path, database_path):
    """Insert new records atomically. An existing key must match its stored record."""
    with closing(load_workbook(workbook_path, read_only=True, data_only=True)) as book:
        with closing(sqlite3.connect(database_path)) as db, db:
            db.execute("PRAGMA foreign_keys=ON")
            db.execute("BEGIN IMMEDIATE")
            db.execute("CREATE TABLE IF NOT EXISTS users (user_id TEXT PRIMARY KEY, profile TEXT NOT NULL)")
            db.execute("""CREATE TABLE IF NOT EXISTS daily_logs (
                user_id TEXT NOT NULL REFERENCES users(user_id), date TEXT NOT NULL,
                log_id TEXT NOT NULL UNIQUE, measurements TEXT NOT NULL, PRIMARY KEY(user_id, date))""")
            for location, row in rows(book["Users"], {"User ID"}):
                uid = identifier(row, "User ID", location)
                profile = json.dumps(row, default=calendar_date, sort_keys=True)
                existing = db.execute("SELECT profile FROM users WHERE user_id=?", (uid,)).fetchone()
                if existing is None:
                    db.execute("INSERT INTO users VALUES (?,?)", (uid, profile))
                elif existing != (profile,):
                    raise ValueError(f"{location}: conflicting profile for {uid}")
            for location, row in rows(book["Daily_Logs"], {"User ID", "Log ID", "Date"}):
                uid = identifier(row, "User ID", location)
                log_id = identifier(row, "Log ID", location)
                try:
                    day = calendar_date(row.pop("Date"))
                except (ValueError, TypeError) as exc:
                    raise ValueError(f"{location}: invalid Date") from exc
                measurements = json.dumps(row, sort_keys=True, allow_nan=False)
                existing = db.execute("SELECT log_id, measurements FROM daily_logs WHERE user_id=? AND date=?",
                                      (uid, day)).fetchone()
                if existing == (log_id, measurements):
                    continue
                try:
                    db.execute("INSERT INTO daily_logs VALUES (?,?,?,?)", (uid, day, log_id, measurements))
                except sqlite3.IntegrityError as exc:
                    raise ValueError(f"{location}: unknown user or conflicting log for {uid} on {day}") from exc


def historical_logs(database_path, user_id):
    """Return the analytics request shape with original workbook measurement labels."""
    with closing(sqlite3.connect(database_path)) as db:
        if db.execute("SELECT 1 FROM users WHERE user_id=?", (user_id,)).fetchone() is None:
            raise KeyError(user_id)
        records = db.execute("SELECT date, measurements FROM daily_logs WHERE user_id=? ORDER BY date", (user_id,))
        return {"user_id": user_id, "logs": [{"date": day, "measurements": json.loads(data)} for day, data in records]}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("workbook")
    parser.add_argument("database")
    args = parser.parse_args()
    import_workbook(args.workbook, args.database)
