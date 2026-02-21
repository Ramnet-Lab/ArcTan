from __future__ import annotations

import os
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from .compute import (
    DEFAULT_REFRACTION_COEFF,
    HIGH_DETAIL_SAMPLE_STEP_M,
    TERRAIN_MODE,
    horizon_splat,
    terrain_elevation_m,
    terrain_profile,
)
from .schemas import HorizonSplatRequest, TerrainProfileRequest

app = FastAPI(title="ArcTan Terrain Horizon", version="0.2.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.mount("/static", StaticFiles(directory="static"), name="static")
LOCAL_TILE_DIR = os.getenv("ARCTAN_TILE_DIR", "data/tiles")
LOCAL_TILE_MOUNTED = os.path.isdir(LOCAL_TILE_DIR)
if LOCAL_TILE_MOUNTED:
    app.mount("/tiles", StaticFiles(directory=LOCAL_TILE_DIR), name="tiles")


def _available_tile_zooms(tile_dir: str) -> list[int]:
    try:
        root = Path(tile_dir)
        if not root.is_dir():
            return []
        zooms = []
        for child in root.iterdir():
            if not child.is_dir():
                continue
            try:
                zooms.append(int(child.name))
            except ValueError:
                continue
        return sorted(set(zooms))
    except Exception:  # noqa: BLE001
        return []


@app.get("/")
def index() -> FileResponse:
    return FileResponse("static/index.html")


@app.get("/api/v1/health")
def health() -> dict:
    return {
        "ok": True,
        "service": "arctan-horizon",
        "terrain_mode": TERRAIN_MODE,
        "local_tiles": LOCAL_TILE_MOUNTED,
        "tile_dir": LOCAL_TILE_DIR,
    }


@app.get("/api/v1/capabilities")
def capabilities() -> dict:
    zooms = _available_tile_zooms(LOCAL_TILE_DIR)
    return {
        "terrain_mode": TERRAIN_MODE,
        "local_tiles": {
            "mounted": LOCAL_TILE_MOUNTED,
            "path": LOCAL_TILE_DIR,
            "url_template": "/tiles/{z}/{x}/{y}.png",
            "available_zooms": zooms,
            "max_available_zoom": (max(zooms) if zooms else None),
        },
        "sampling": {
            "azimuth_step_deg": {"min": 0.1, "max": 30, "default": 2},
            "sample_step_m": {"fixed": HIGH_DETAIL_SAMPLE_STEP_M},
            "horizon_range_km": {"mode": "auto_physical_horizon"},
            "refraction_coeff": {"min": 0.0, "max": 0.5, "default": DEFAULT_REFRACTION_COEFF},
        },
    }


@app.post("/api/v1/horizon-splat")
def create_horizon_splat(payload: HorizonSplatRequest) -> dict:
    observer_ground = terrain_elevation_m(payload.observer.lat, payload.observer.lon) + payload.observer.height_m
    result = horizon_splat(
        payload.observer.lat,
        payload.observer.lon,
        observer_ground,
        payload.sampling.azimuth_step_deg,
        payload.sampling.refraction_coeff,
    )
    result["terrain_mode"] = TERRAIN_MODE
    return result


@app.post("/api/v1/terrain-profile")
def create_terrain_profile(payload: TerrainProfileRequest) -> dict:
    observer_ground = terrain_elevation_m(payload.observer.lat, payload.observer.lon) + payload.observer.height_m
    result = terrain_profile(
        payload.observer.lat,
        payload.observer.lon,
        observer_ground,
        payload.target.lat,
        payload.target.lon,
        payload.sampling.refraction_coeff,
    )
    result["terrain_mode"] = TERRAIN_MODE
    return result
