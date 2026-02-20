from __future__ import annotations

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from .compute import ORBIT_MODE, GridSpec, TERRAIN_MODE, cell_polygon, terrain_elevation_m, terrain_visibility_metrics
from .schemas import JobCreateResponse, JobStatusResponse, ViewshedJobRequest
from .state import job_store

app = FastAPI(title="ArcTan Viewshed API", version="0.1.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.mount("/static", StaticFiles(directory="static"), name="static")


@app.get("/")
def index() -> FileResponse:
    return FileResponse("static/index.html")


@app.get("/api/v1/health")
def health() -> dict:
    return {"ok": True, "service": "arctan"}


@app.get("/api/v1/capabilities")
def capabilities() -> dict:
    return {
        "max_aoi_cells": None,
        "max_time_steps": None,
        "sampling": {"grid_m": {"min": 10, "max": None}, "timestep_s": {"min": 1, "max": None}},
        "options": {"compute_workers": {"min": 1, "max": None, "default": "auto"}},
        "terrain_mode": TERRAIN_MODE,
        "orbit_mode": ORBIT_MODE,
    }


@app.post("/api/v1/jobs/viewshed", response_model=JobCreateResponse)
def create_viewshed_job(payload: ViewshedJobRequest) -> JobCreateResponse:
    rec, cache_hit = job_store.create_or_reuse(payload)
    return JobCreateResponse(job_id=rec.job_id, status=rec.status, cache_hit=cache_hit)


@app.get("/api/v1/jobs/{job_id}", response_model=JobStatusResponse)
def job_status(job_id: str) -> JobStatusResponse:
    rec = job_store.get(job_id)
    if not rec:
        raise HTTPException(status_code=404, detail="job not found")
    return JobStatusResponse(
        job_id=rec.job_id,
        status=rec.status,
        progress_pct=rec.progress_pct,
        eta_s=rec.eta_s,
        time_index_done=rec.time_index_done,
        time_index_total=rec.time_index_total,
        error=rec.error,
    )


@app.get("/api/v1/jobs/{job_id}/timeline")
def job_timeline(job_id: str) -> dict:
    rec = job_store.get(job_id)
    if not rec:
        raise HTTPException(status_code=404, detail="job not found")
    if rec.status != "completed" or not rec.result:
        raise HTTPException(status_code=409, detail="job not completed")
    return {
        "job_id": rec.job_id,
        "bins": rec.result["timeline"],
        "timestep_s": rec.payload.sampling.timestep_s,
    }


@app.get("/api/v1/jobs/{job_id}/map")
def job_map(job_id: str, time_index: int = Query(ge=0), format: str = Query(default="indexes")) -> dict:
    rec = job_store.get(job_id)
    if not rec:
        raise HTTPException(status_code=404, detail="job not found")
    if rec.status != "completed" or not rec.result:
        raise HTTPException(status_code=409, detail="job not completed")

    frames = rec.result["frames"]
    if time_index >= len(frames):
        raise HTTPException(status_code=400, detail="time_index out of range")

    grid = rec.result["grid"]
    frame = frames[time_index]
    if format not in {"indexes", "geojson"}:
        raise HTTPException(status_code=400, detail="format must be 'indexes' or 'geojson'")

    payload = {
        "job_id": rec.job_id,
        "time_index": time_index,
        "timestamp_utc": frame["timestamp_utc"],
        "overlay_style": {"fill": "#d11f1f", "fill_opacity": 0.45, "stroke": "#d11f1f"},
        "terrain_mode": TERRAIN_MODE,
        "orbit_mode": rec.result.get("orbit_mode", ORBIT_MODE),
        "grid": grid,
        "sat": frame["sat"],
        "visible_cells": len(frame["visible_indexes"]),
        "encoding": format,
    }

    if format == "indexes":
        payload["visible_indexes"] = frame["visible_indexes"]
        return payload

    cols = grid["cols"]
    features = []
    grid_spec = GridSpec(
        min_lon=grid["min_lon"],
        min_lat=grid["min_lat"],
        max_lon=grid["max_lon"],
        max_lat=grid["max_lat"],
        rows=grid["rows"],
        cols=grid["cols"],
        lat_step=grid["lat_step"],
        lon_step=grid["lon_step"],
    )
    for idx in frame["visible_indexes"]:
        row = idx // cols
        col = idx % cols
        polygon = cell_polygon(grid_spec, row, col)
        features.append(
            {
                "type": "Feature",
                "properties": {"idx": idx},
                "geometry": {"type": "Polygon", "coordinates": [polygon]},
            }
        )

    payload["los_polygons_geojson"] = {"type": "FeatureCollection", "features": features}
    return payload


@app.get("/api/v1/jobs/{job_id}/probe")
def job_probe(
    job_id: str,
    time_index: int = Query(ge=0),
    lat: float = Query(ge=-90, le=90),
    lon: float = Query(ge=-180, le=180),
) -> dict:
    rec = job_store.get(job_id)
    if not rec:
        raise HTTPException(status_code=404, detail="job not found")
    if rec.status != "completed" or not rec.result:
        raise HTTPException(status_code=409, detail="job not completed")

    frames = rec.result["frames"]
    if time_index >= len(frames):
        raise HTTPException(status_code=400, detail="time_index out of range")

    sat = frames[time_index]["sat"]
    terrain = terrain_elevation_m(lat, lon)
    metrics = terrain_visibility_metrics(
        sat["lat"], sat["lon"], sat["alt_m"], lat, lon, terrain
    )
    return {
        "job_id": rec.job_id,
        "time_index": time_index,
        "timestamp_utc": frames[time_index]["timestamp_utc"],
        "point": {"lat": lat, "lon": lon},
        "terrain_mode": TERRAIN_MODE,
        "orbit_mode": rec.result.get("orbit_mode", ORBIT_MODE),
        "terrain_elevation_m": round(terrain, 3),
        "visible": metrics["visible"],
        "terrain_horizon_angle_deg": (
            None
            if metrics["terrain_horizon_angle_deg"] is None
            else round(metrics["terrain_horizon_angle_deg"], 3)
        ),
        "terrain_margin_deg": None if metrics["terrain_margin_deg"] is None else round(metrics["terrain_margin_deg"], 3),
        "los_clearance_m": (
            None
            if metrics["blocking_peak_elevation_m"] is None
            else round(metrics["blocking_peak_elevation_m"] - terrain, 3)
        ),
        "sat": {
            "azimuth_deg": round(metrics["azimuth_deg"], 3),
            "elevation_deg": round(metrics["sat_elevation_deg"], 3),
            "range_km": round(metrics["range_m"] / 1000.0, 3),
        },
        "blocking_peak_elevation_m": (
            None if metrics["blocking_peak_elevation_m"] is None else round(metrics["blocking_peak_elevation_m"], 3)
        ),
        "blocking_peak_distance_km": (
            None if metrics["blocking_peak_distance_km"] is None else round(metrics["blocking_peak_distance_km"], 3)
        ),
    }


@app.get("/api/v1/jobs/{job_id}/ground-track")
def job_ground_track(job_id: str) -> dict:
    rec = job_store.get(job_id)
    if not rec:
        raise HTTPException(status_code=404, detail="job not found")
    if rec.status != "completed" or not rec.result:
        raise HTTPException(status_code=409, detail="job not completed")

    coordinates = [[frame["sat"]["lon"], frame["sat"]["lat"]] for frame in rec.result["frames"]]
    return {
        "job_id": rec.job_id,
        "orbit_mode": rec.result.get("orbit_mode", ORBIT_MODE),
        "ground_track_geojson": {
            "type": "FeatureCollection",
            "features": [
                {
                    "type": "Feature",
                    "properties": {"kind": "ground_track"},
                    "geometry": {"type": "LineString", "coordinates": coordinates},
                }
            ],
        },
    }
