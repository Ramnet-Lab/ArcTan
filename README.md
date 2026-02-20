# ArcTan (CPU-Only Terrain Viewshed)

ArcTan is a server-compute satellite viewshed prototype:

- All LOS/viewshed computation is done server-side on CPU.
- The frontend is render-only (2D Leaflet UI).
- Red map overlay shows areas with direct satellite line-of-sight over terrain.
- Bottom timeline turns red where the observer coordinate is in viewshed.
- Hover probe returns terrain elevation and LOS metrics for the hovered point.

## Quick Start

1. Create and activate a Python virtual environment.
2. Install dependencies:

```bash
pip install -r requirements.txt
```

3. Run the app:

```bash
uvicorn app.main:app --reload
```

4. Open `http://127.0.0.1:8000`.

## API Endpoints

- `POST /api/v1/jobs/viewshed` - create or reuse a compute job.
- `GET /api/v1/jobs/{job_id}` - job status/progress.
- `GET /api/v1/jobs/{job_id}/timeline` - bins with `observer_in_viewshed`.
- `GET /api/v1/jobs/{job_id}/map?time_index=N&format=indexes|geojson` - red LOS footprint (default compact indexes for speed).
- `GET /api/v1/jobs/{job_id}/probe?time_index=N&lat=..&lon=..` - elevation/LOS tooltip data.
- `GET /api/v1/jobs/{job_id}/ground-track` - satellite ground-track GeoJSON line.
- `GET /api/v1/health` - health check.
- `GET /api/v1/capabilities` - server limits.

## Notes

- Terrain elevation now uses SRTM data when available (`srtm.py`) and falls back to synthetic terrain if SRTM is unavailable for a point.
- You can force synthetic terrain for testing with `ARCTAN_TERRAIN_MODE=synthetic`.
- Orbit propagation uses SGP4 when available (`ARCTAN_ORBIT_MODE=sgp4`, default), with synthetic fallback.
- The current ECEF conversion is an approximate TEME->ECEF rotation (GMST only), so tracks are good for visualization/planning but not survey-grade.
- Probe responses include both geometric elevation (`sat.elevation_deg`) and terrain-aware margin (`terrain_margin_deg`).
- Performance: map rendering defaults to compact `visible_indexes` encoding to avoid building huge per-cell GeoJSON on every frame.
- You can increase parallel CPU compute by sending `options.compute_workers` in job requests (or using the UI `Compute Workers` field).
