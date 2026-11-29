"""Serve the V12 demo and its scripts from the backend's origin."""

from pathlib import Path

from fastapi import APIRouter
from fastapi.responses import FileResponse

router = APIRouter(include_in_schema=False)
PROJECT_ROOT = Path(__file__).resolve().parents[3]


@router.get("/demo", response_class=FileResponse)
def demo():
    return FileResponse(PROJECT_ROOT / "wavesix-v12.html", media_type="text/html",
                        headers={"Cache-Control": "no-cache"})


@router.get("/wavesix-api.js", response_class=FileResponse)
def api_client():
    return FileResponse(PROJECT_ROOT / "wavesix-api.js", media_type="text/javascript")


@router.get("/wavesix-v12-backend.js", response_class=FileResponse)
def demo_integration():
    return FileResponse(PROJECT_ROOT / "wavesix-v12-backend.js", media_type="text/javascript")
