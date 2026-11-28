"""FastAPI entry point and middleware configuration."""

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .api.health import router as health_router
from .config import get_cors_origins

app = FastAPI(title="WAVESIX Backend", version="0.1.0")

origins = get_cors_origins()
if origins:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=origins,
        allow_methods=["GET"],
    )

app.include_router(health_router)
