"""Development configuration for the API."""

import os
from pathlib import Path

from dotenv import dotenv_values

ENV_FILE = Path(__file__).resolve().parents[1] / ".env"


def get_cors_origins() -> list[str]:
    """Read browser origins, preferring the process environment to .env."""
    name = "WAVESIX_CORS_ORIGINS"
    value = os.environ.get(name)
    if value is None:
        value = dotenv_values(ENV_FILE, interpolate=False).get(name) or ""

    origins = [origin.strip() for origin in value.split(",") if origin.strip()]
    if "*" in origins:
        raise ValueError(f"{name} must list explicit browser origins")
    return origins
