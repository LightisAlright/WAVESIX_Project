# Import historical wellbeing logs

From backend/, install requirements.txt and run:

    python -m app.db.ingestion "/path/to/WAVESIX - Dataset.xlsx" /path/to/wavesix.sqlite3

The target database directory must exist. Read a profile's history with
app.db.ingestion.historical_logs(database_path, user_id). An unknown ID raises
KeyError. Known users with no logs return an empty list.

Users and Daily_Logs supply the source records. Weekly_Activity is derived.
Measurement keys retain the Excel column labels for a lossless handoff to the
analytics adapter. Dates are ISO calendar dates. Blank measurements become
JSON null, while an unlogged day contributes no record. The importer skips
identical rows on repeat imports and rejects conflicts atomically. Intentional
corrections to existing data belong in the editing workflow.
