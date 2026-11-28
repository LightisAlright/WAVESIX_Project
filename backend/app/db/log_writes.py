"""Atomic updates to one user's daily wellbeing log."""
import json
from uuid import uuid4

from .user_reads import MEASUREMENTS

CATEGORIES = MEASUREMENTS[0]
WRITABLE_FIELDS = frozenset(MEASUREMENTS[1:])
FIVE_POINT = {key for key in WRITABLE_FIELDS if key.endswith("(1-5)")}
TEN_POINT = {key for key in WRITABLE_FIELDS if key.endswith("(0-10)")}
COUNTS = {
    "Nutrition: caffeine drinks", "Nutrition: water glasses",
    "Movement: steps", "Movement: minutes walked", "Movement: exercise minutes",
    "Relaxation: minutes", "Weather: minutes spent outside",
}


def validate_measurements(measurements):
    if not measurements:
        raise ValueError("Provide at least one measurement")
    for key, value in measurements.items():
        if key not in WRITABLE_FIELDS:
            raise ValueError(f"Unknown or read-only measurement: {key}")
        if value is None:
            continue
        if key in FIVE_POINT:
            valid = type(value) is int and 1 <= value <= 5
        elif key in TEN_POINT:
            valid = type(value) is int and 0 <= value <= 10
        elif key in COUNTS:
            valid = type(value) is int and value >= 0
        elif key == "Nutrition: alcohol units":
            valid = type(value) in (int, float) and 0 <= value < float("inf")
        elif key == "Weather: temperature (°C)":
            valid = type(value) in (int, float) and -float("inf") < value < float("inf")
        elif key in {"Nutrition: gluten or dairy eaten", "Nutrition: meat eaten"}:
            valid = value in ("Yes", "No")
        else:
            valid = isinstance(value, str) and bool(value.strip()) and len(value) <= 1000
        if not valid:
            raise ValueError(f"Invalid value for {key}")


def save_log(db, user_id, day, measurements):
    validate_measurements(measurements)
    with db:
        db.execute("BEGIN IMMEDIATE")
        if db.execute("SELECT 1 FROM users WHERE user_id=?", (user_id,)).fetchone() is None:
            raise KeyError(user_id)
        existing = db.execute(
            "SELECT log_id, measurements FROM daily_logs WHERE user_id=? AND date=?",
            (user_id, day),
        ).fetchone()
        if existing:
            log_id, payload = existing
            values = json.loads(payload)
        else:
            log_id, values = f"manual-{uuid4().hex}", {}
        values.update(measurements)
        # Weather is supplementary to the workbook's six wellbeing categories.
        values[CATEGORIES] = len({
            key.split(":", 1)[0] for key in WRITABLE_FIELDS
            if not key.startswith("Weather:") and values.get(key) is not None
        })
        db.execute(
            """INSERT INTO daily_logs (user_id, date, log_id, measurements) VALUES (?, ?, ?, ?)
               ON CONFLICT (user_id, date) DO UPDATE SET measurements=excluded.measurements""",
            (user_id, day, log_id, json.dumps(values, allow_nan=False, sort_keys=True)),
        )
    return [log_id, user_id, day, *(values.get(key) for key in MEASUREMENTS)]
