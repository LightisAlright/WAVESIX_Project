"""Development configuration for the API."""

import logging
import os
from pathlib import Path
from urllib.parse import urlsplit

from dotenv import dotenv_values
from pydantic import BaseModel, Field, SecretStr, ValidationError, field_validator

ENV_FILE = Path(__file__).resolve().parents[1] / ".env"
logger = logging.getLogger(__name__)


class AISettings(BaseModel):
    enabled: bool = False
    provider: str = "ollama"
    model: str | None = None
    ollama_url: str = "http://127.0.0.1:11434"
    api_key: SecretStr | None = None
    timeout_seconds: float | None = Field(default=None, gt=0, le=30)
    max_output_tokens: int = Field(default=350, ge=64, le=1000)
    max_retries: int = Field(default=0, ge=0, le=2)
    max_requests: int = Field(default=1, ge=0, le=3)

    @property
    def model_name(self) -> str:
        if self.model is not None:
            return self.model.strip()
        return {"ollama": "qwen2.5:0.5b", "openai": "gpt-4.1-mini"}.get(self.provider, "")

    @property
    def attempt_timeout(self) -> float:
        if self.timeout_seconds is not None:
            return self.timeout_seconds
        return 5.0 if self.provider == "ollama" else 3.0

    @field_validator("ollama_url")
    @classmethod
    def validate_ollama_url(cls, value: str) -> str:
        value = value.strip().rstrip("/")
        url = urlsplit(value)
        if (
            url.scheme != "http"
            or url.hostname not in {"127.0.0.1", "::1", "localhost"}
            or url.username is not None
            or url.port == 0
            or value.endswith(":")
            or value != f"http://{url.netloc}"
        ):
            raise ValueError("Ollama URL must be a loopback HTTP origin")
        return value


def get_ai_settings() -> AISettings:
    """Read optional AI settings, with process values overriding .env."""
    dotenv = dotenv_values(ENV_FILE, interpolate=False)
    values = {}
    for field in AISettings.model_fields:
        name = f"WAVESIX_AI_{field.upper()}"
        value = os.environ.get(name, dotenv.get(name))
        if value is not None:
            values[field] = value
    try:
        return AISettings.model_validate(values)
    except ValidationError:
        logger.warning("Invalid WAVESIX AI configuration. Using templates.")
        return AISettings()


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
