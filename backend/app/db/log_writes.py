"""Atomic updates to one user's daily wellbeing log."""
import json
from uuid import uuid4

from .user_reads import MEASUREMENTS, V12_MEASUREMENTS, format_log

STEPS = "Movement: steps"
SLEEP_DURATION = "Sleep: duration"
SLEEP_MINUTES = "Sleep: minutes"
WATCH_SOURCE = "simulated_apple_watch"
SOURCE_FIELDS = {STEPS: "Movement: steps source", SLEEP_DURATION: "Sleep: duration source"}
CATEGORIES = MEASUREMENTS[0]
WRITABLE_FIELDS = frozenset((*MEASUREMENTS[1:], *V12_MEASUREMENTS))
V12_INTEGERS = {"Nutrition: estimated kcal": (0, 10000), "Nutrition: portion g": (1, 10000)}
V12_TEXT_LIMITS = {"Nutrition: meal": 100, "Nutrition: food items": 500,
                   "Nutrition: photo uncertainty": 250}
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
        if key in V12_INTEGERS:
            minimum, maximum = V12_INTEGERS[key]
            valid = type(value) is int and minimum <= value <= maximum
        elif key in FIVE_POINT:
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
            valid = (isinstance(value, str) and bool(value.strip())
                     and len(value) <= V12_TEXT_LIMITS.get(key, 1000))
        if not valid:
            raise ValueError(f"Invalid value for {key}")


def _apply_measurements(values, measurements, watch_minutes):
    for key, value in measurements.items():
        source_field = SOURCE_FIELDS.get(key)
        if watch_minutes is not None and values.get(key) is not None:
            continue
        values[key] = value
        if source_field is None:
            continue
        source = WATCH_SOURCE if watch_minutes is not None else "manual"
        values[source_field] = source if value is not None else None
        if key == SLEEP_DURATION:
            values[SLEEP_MINUTES] = watch_minutes


def _save_log(db, user_id, day, measurements, *, watch_minutes=None):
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
        if watch_minutes is not None and all(values.get(key) is not None for key in measurements):
            return log_id, values
        _apply_measurements(values, measurements, watch_minutes)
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
    return log_id, values


def save_log(db, user_id, day, measurements):
    log_id, values = _save_log(db, user_id, day, measurements)
    return format_log(log_id, user_id, day, values)


def sync_watch(db, user_id, day):
    """Fill missing fields with the same sample the V8 demo uses."""
    log_id, values = _save_log(
        db, user_id, day, {STEPS: 8426, SLEEP_DURATION: "7 to 8 hours"}, watch_minutes=462
    )
    return _watch_view(log_id, user_id, day, values)


def watch_status(db, user_id, day):
    row = db.execute(
        "SELECT log_id, measurements FROM daily_logs WHERE user_id=? AND date=?",
        (user_id, day),
    ).fetchone()
    if row is None:
        return None
    log_id, payload = row
    return _watch_view(log_id, user_id, day, json.loads(payload))


def _watch_view(log_id, user_id, day, values):
    return {
        "log": format_log(log_id, user_id, day, values),
        "steps_source": values.get(SOURCE_FIELDS[STEPS]),
        "sleep_source": values.get(SOURCE_FIELDS[SLEEP_DURATION]),
        "sleep_minutes": values.get(SLEEP_MINUTES),
    }
