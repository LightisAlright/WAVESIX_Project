"""FastAPI entry point and middleware configuration."""

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .api.demo import router as demo_router
from .api.experiments import router as experiments_router
from .api.health import router as health_router
from .api.users import router as users_router
from .api.insights import router as insights_router
from .config import get_cors_origins

app = FastAPI(title="WAVESIX Backend", version="0.1.0")

origins = get_cors_origins()
if origins:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=origins,
        allow_methods=["GET", "PATCH", "POST", "PUT"],
        allow_headers=["Content-Type"],
    )

app.include_router(health_router)
app.include_router(insights_router)
app.include_router(users_router)
app.include_router(experiments_router)
app.include_router(demo_router)
