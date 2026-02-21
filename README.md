# ArcTan (Terrain Horizon Splat)

ArcTan now focuses on one workflow:

- Pick a POI.
- Compute terrain-driven horizon splat around that POI.
- Hover the horizon line to read bearing, horizon angle, peak distance, and peak elevation.

## Quick Start

1. Create and activate a Python virtual environment.
2. Install dependencies:

```bash
pip install -r requirements.txt
```

3. Run the app:

```bash
uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```

4. Open `http://127.0.0.1:8000` locally (or `http://<your-machine-ip>:8000` from another device).

## API Endpoints

- `POST /api/v1/horizon-splat` - compute terrain horizon splat from observer POI.
- `POST /api/v1/terrain-profile` - profile terrain/elevation line between POI and selected target.
- `GET /api/v1/health` - health check.
- `GET /api/v1/capabilities` - terrain mode and sampling limits.

## Notes

- Terrain elevation uses SRTM when available and falls back to synthetic terrain.
- Set `ARCTAN_TERRAIN_MODE=synthetic` to force synthetic terrain.
- Horizon is selected by maximum apparent terrain horizon angle per azimuth, including Earth curvature drop.

## Local Offline Data (Map + Terrain)

The UI now expects local map tiles at `/tiles/{z}/{x}/{y}.png`.

1. Download local raster tiles for your operating area:

```bash
python scripts/prefetch_tiles.py --bbox "-116.5,35.5,-114.0,37.5" --min-zoom 6 --max-zoom 12 --out-dir data/tiles
```

2. Prefetch SRTM terrain tiles for the same area:

```bash
python scripts/prefetch_srtm.py --bbox "-116.5,35.5,-114.0,37.5"
```

3. Run app (optionally point to a custom tile directory):

```bash
ARCTAN_TILE_DIR=data/tiles uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```

If local tiles are missing, map imagery will not render and status will show a local tile warning.

## Optional Python Proxy Frontend

If you want a single Python entrypoint in front of the app (for Cloudflare tunnel routing), run:

```bash
ARCTAN_UPSTREAM=http://127.0.0.1:8000 ARCTAN_TILE_DIR=data/tiles uvicorn proxy_app:app --host 0.0.0.0 --port 8080
```

Then point Cloudflare tunnel to `http://127.0.0.1:8080`.

- `/tiles/*` are served directly from disk by the proxy with long cache headers.
- All other routes are reverse-proxied to the FastAPI app on port `8000`.
