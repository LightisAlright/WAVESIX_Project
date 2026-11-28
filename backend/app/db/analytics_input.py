"""Build the B1 analytics request from current, committed daily logs."""

from datetime import date
from sqlite3 import Connection

from ..services.analytics import AnalyticsRequest, HistoricalLog
from .user_reads import MEASUREMENTS, historical_measurements

ANALYTICS_FIELDS = frozenset(MEASUREMENTS[1:]) - {"Self: note"}


def load_analytics_request(db: Connection, user_id: str) -> AnalyticsRequest:
    """Preserve workbook labels and exclude free text and source metadata."""
    return AnalyticsRequest(
        user_id=user_id,
        logs=[
            HistoricalLog(
                date=date.fromisoformat(day),
                measurements={key: value for key, value in values.items() if key in ANALYTICS_FIELDS},
            )
            for day, values in historical_measurements(db, user_id)
        ],
    )
