"""Development configuration for the API."""

import os
from pathlib import Path
from urllib.parse import urlsplit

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
    for origin in origins:
        try:
            parsed = urlsplit(origin)
            port = parsed.port
            valid = (
                parsed.scheme in {"http", "https"}
                and bool(parsed.hostname)
                and parsed.username is None
                and origin == f"{parsed.scheme}://{parsed.netloc}"
                and not origin.endswith(":")
                and not any(char.isspace() or char == "\\" for char in origin)
                and (port is None or port > 0)
            )
        except ValueError:
            valid = False
        if not valid:
            raise ValueError(
                f"Invalid origin in {name}. Use a browser origin such as "
                "http://localhost:5173, with no path, query or fragment."
            )
    return origins
