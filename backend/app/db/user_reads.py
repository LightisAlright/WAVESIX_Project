"""Read A1 records in the positional format used by the V6 calendar."""
import json

MEASUREMENTS = (
    'Categories logged (of 6)',
    'Sleep: duration',
    'Sleep: quality',
    'Nutrition: caffeine drinks',
    'Nutrition: alcohol units',
    'Nutrition: water glasses',
    'Nutrition: gluten or dairy eaten',
    'Nutrition: meat eaten',
    'Movement: steps',
    'Movement: minutes walked',
    'Movement: exercise type',
    'Movement: exercise minutes',
    'Movement: exercised with',
    'Relaxation: minutes',
    'Relaxation: activity',
    'Relationships: people seen face to face',
    'Relationships: how nourishing (1-5)',
    'Self: mood (1-5)',
    'Self: energy (1-5)',
    'Self: stress (1-5)',
    'Self: pain (0-10)',
    'Self: bloating (0-10)',
    'Self: note',
    'Weather: temperature (°C)',
    'Weather: conditions',
    'Weather: minutes spent outside',
)

V12_MEASUREMENTS = (
    "Nutrition: meal", "Nutrition: estimated kcal", "Nutrition: food items",
    "Nutrition: photo uncertainty", "Nutrition: portion g", "Nutrition: meal source",
    "Nutrition: calorie source", "Nutrition: note", "Weather: source", "Weather: note",
    "Movement: intensity", "Self: pain location", "Self: pain type",
    "Self: bloating timing", "Self: bloating discomfort",
)


def profile(uid, payload):
    return {"id": uid, "goal": json.loads(payload).get("Main goal")}


def get_profile(db, uid):
    row = db.execute("SELECT profile FROM users WHERE user_id=?", (uid,)).fetchone()
    if row is None:
        return None
    return profile(uid, row[0])


def format_log(log_id, uid, day, values):
    row = [log_id, uid, day, *(values.get(key) for key in MEASUREMENTS)]
    extra = [values.get(key) for key in V12_MEASUREMENTS]
    if any(value is not None for value in extra):
        row.extend(extra)
    return row


def log_rows(db, uid, start, end):
    sql = "SELECT log_id, date, measurements FROM daily_logs WHERE user_id=?"
    params = [uid]
    if start:
        sql += " AND date>=?"
        params.append(start.isoformat())
    if end:
        sql += " AND date<=?"
        params.append(end.isoformat())
    rows = []
    for log_id, day, payload in db.execute(sql + " ORDER BY date", params):
        values = json.loads(payload)
        rows.append(format_log(log_id, uid, day, values))
    return rows


def historical_measurements(db, uid):
    """Read the stored measurements for an existing profile in date order."""
    if db.execute("SELECT 1 FROM users WHERE user_id=?", (uid,)).fetchone() is None:
        raise KeyError(uid)
    records = db.execute(
        "SELECT date, measurements FROM daily_logs WHERE user_id=? ORDER BY date", (uid,)
    )
    return [(day, json.loads(data)) for day, data in records]
