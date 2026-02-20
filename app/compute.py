from __future__ import annotations

import hashlib
import json
import math
import os
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from datetime import datetime, timezone
from functools import lru_cache

try:
    import srtm  # type: ignore
except Exception:  # noqa: BLE001
    srtm = None

try:
    from sgp4.api import Satrec, jday  # type: ignore
except Exception:  # noqa: BLE001
    Satrec = None
    jday = None

from .schemas import ViewshedJobRequest

EARTH_RADIUS_M = 6371000.0
TERRAIN_MODE = os.getenv("ARCTAN_TERRAIN_MODE", "srtm")
ORBIT_MODE = os.getenv("ARCTAN_ORBIT_MODE", "sgp4")
_SRTM_DATA = None
_PROCESS_CELL_POINTS: list[tuple[float, float, float]] | None = None
_PROCESS_COLS = 0


def _deg2rad(value: float) -> float:
    return value * math.pi / 180.0


def _rad2deg(value: float) -> float:
    return value * 180.0 / math.pi


def _wrap_lon(lon: float) -> float:
    return ((lon + 180.0) % 360.0) - 180.0


def lla_to_ecef(lat_deg: float, lon_deg: float, alt_m: float) -> tuple[float, float, float]:
    lat = _deg2rad(lat_deg)
    lon = _deg2rad(lon_deg)
    r = EARTH_RADIUS_M + alt_m
    x = r * math.cos(lat) * math.cos(lon)
    y = r * math.cos(lat) * math.sin(lon)
    z = r * math.sin(lat)
    return x, y, z


def ecef_to_lla(x: float, y: float, z: float) -> tuple[float, float, float]:
    lon = math.atan2(y, x)
    p = math.sqrt(x * x + y * y)
    lat = math.atan2(z, p)
    r = math.sqrt(x * x + y * y + z * z)
    alt = r - EARTH_RADIUS_M
    return _rad2deg(lat), _rad2deg(lon), alt


def enu_vector(
    origin_lat_deg: float,
    origin_lon_deg: float,
    origin_ecef: tuple[float, float, float],
    target_ecef: tuple[float, float, float],
) -> tuple[float, float, float]:
    lat = _deg2rad(origin_lat_deg)
    lon = _deg2rad(origin_lon_deg)
    dx = target_ecef[0] - origin_ecef[0]
    dy = target_ecef[1] - origin_ecef[1]
    dz = target_ecef[2] - origin_ecef[2]
    east = -math.sin(lon) * dx + math.cos(lon) * dy
    north = -math.sin(lat) * math.cos(lon) * dx - math.sin(lat) * math.sin(lon) * dy + math.cos(lat) * dz
    up = math.cos(lat) * math.cos(lon) * dx + math.cos(lat) * math.sin(lon) * dy + math.sin(lat) * dz
    return east, north, up


def az_el_range(
    target_lat_deg: float,
    target_lon_deg: float,
    target_alt_m: float,
    sat_lat_deg: float,
    sat_lon_deg: float,
    sat_alt_m: float,
) -> tuple[float, float, float]:
    target_ecef = lla_to_ecef(target_lat_deg, target_lon_deg, target_alt_m)
    sat_ecef = lla_to_ecef(sat_lat_deg, sat_lon_deg, sat_alt_m)
    east, north, up = enu_vector(target_lat_deg, target_lon_deg, target_ecef, sat_ecef)
    az = (_rad2deg(math.atan2(east, north)) + 360.0) % 360.0
    horizontal = math.sqrt(east * east + north * north)
    el = _rad2deg(math.atan2(up, horizontal))
    rng = math.sqrt(east * east + north * north + up * up)
    return az, el, rng


def terrain_elevation_m(lat_deg: float, lon_deg: float) -> float:
    lat_q = round(lat_deg, 4)
    lon_q = round(lon_deg, 4)
    return _terrain_elevation_cached(lat_q, lon_q)


@lru_cache(maxsize=600000)
def _terrain_elevation_cached(lat_deg: float, lon_deg: float) -> float:
    if TERRAIN_MODE != "synthetic":
        real = _srtm_elevation_m(lat_deg, lon_deg)
        if real is not None:
            return real

    return _synthetic_terrain_elevation_m(lat_deg, lon_deg)


def _srtm_elevation_m(lat_deg: float, lon_deg: float) -> float | None:
    global _SRTM_DATA
    if srtm is None:
        return None
    try:
        if _SRTM_DATA is None:
            _SRTM_DATA = srtm.get_data()
        elev = _SRTM_DATA.get_elevation(lat_deg, lon_deg)
        if elev is None:
            return None
        return float(elev)
    except Exception:  # noqa: BLE001
        return None


def _synthetic_terrain_elevation_m(lat_deg: float, lon_deg: float) -> float:
    lat = _deg2rad(lat_deg)
    lon = _deg2rad(lon_deg)
    hill = 420.0 * math.sin(3.3 * lat) * math.cos(2.8 * lon)
    ridge = 560.0 * math.sin(0.7 * lon + 1.6 * lat)
    spur = 320.0 * math.sin(7.4 * lat + 4.7 * lon)
    base = 900.0 + hill + ridge + spur
    return max(0.0, base)


def sat_subpoint(
    observer_lat: float,
    observer_lon: float,
    tle_line1: str,
    tle_line2: str,
    t_seconds: float,
    absolute_timestamp: float | None = None,
) -> tuple[float, float, float]:
    if ORBIT_MODE != "synthetic" and Satrec is not None and jday is not None and absolute_timestamp is not None:
        real = _sat_subpoint_sgp4(tle_line1, tle_line2, absolute_timestamp)
        if real is not None:
            return real

    seed = hashlib.sha256(f"{tle_line1}|{tle_line2}".encode("utf-8")).digest()
    phase = int.from_bytes(seed[:4], "big") / (2**32) * (2 * math.pi) + 0.4
    omega = 2.0 * math.pi / (92 * 60)
    lat = observer_lat + 18.0 * math.sin(omega * t_seconds + phase)
    lon = observer_lon + 24.0 * math.cos(omega * t_seconds + phase * 0.7)
    return max(-85.0, min(85.0, lat)), _wrap_lon(lon), 550000.0


@lru_cache(maxsize=128)
def _satrec_from_tle(line1: str, line2: str):
    if Satrec is None:
        return None
    try:
        return Satrec.twoline2rv(line1, line2)
    except Exception:  # noqa: BLE001
        return None


def _gmst_rad(jd: float, fr: float) -> float:
    t_ut1 = ((jd - 2451545.0) + fr) / 36525.0
    theta_deg = (
        280.46061837
        + 360.98564736629 * ((jd - 2451545.0) + fr)
        + 0.000387933 * t_ut1 * t_ut1
        - (t_ut1 * t_ut1 * t_ut1) / 38710000.0
    )
    return _deg2rad(theta_deg % 360.0)


def _sat_subpoint_sgp4(tle_line1: str, tle_line2: str, absolute_timestamp: float) -> tuple[float, float, float] | None:
    if Satrec is None or jday is None:
        return None

    sat = _satrec_from_tle(tle_line1, tle_line2)
    if sat is None:
        return None

    dt = datetime.fromtimestamp(absolute_timestamp, tz=timezone.utc)
    jd, fr = jday(dt.year, dt.month, dt.day, dt.hour, dt.minute, dt.second + dt.microsecond * 1e-6)
    err, teme_pos_km, _teme_vel_km_s = sat.sgp4(jd, fr)
    if err != 0:
        return None

    theta = _gmst_rad(jd, fr)
    cos_t = math.cos(theta)
    sin_t = math.sin(theta)
    xt, yt, zt = teme_pos_km

    # Approximate TEME -> ECEF rotation with GMST.
    x = cos_t * xt + sin_t * yt
    y = -sin_t * xt + cos_t * yt
    z = zt
    lat, lon, alt_m = ecef_to_lla(x * 1000.0, y * 1000.0, z * 1000.0)
    return lat, lon, max(0.0, alt_m)


def destination_point(lat_deg: float, lon_deg: float, bearing_deg: float, distance_m: float) -> tuple[float, float]:
    lat1 = _deg2rad(lat_deg)
    lon1 = _deg2rad(lon_deg)
    brng = _deg2rad(bearing_deg)
    ang = distance_m / EARTH_RADIUS_M
    lat2 = math.asin(math.sin(lat1) * math.cos(ang) + math.cos(lat1) * math.sin(ang) * math.cos(brng))
    lon2 = lon1 + math.atan2(
        math.sin(brng) * math.sin(ang) * math.cos(lat1),
        math.cos(ang) - math.sin(lat1) * math.sin(lat2),
    )
    return _rad2deg(lat2), _wrap_lon(_rad2deg(lon2))


def terrain_horizon_angle(
    point_lat: float,
    point_lon: float,
    point_alt_m: float,
    azimuth_deg: float,
    max_distance_m: float,
) -> tuple[float, float | None, float | None]:
    horizon_angle = -90.0
    peak_elev = None
    peak_dist_km = None
    step_m = 4000.0
    distance = step_m
    while distance <= max_distance_m:
        s_lat, s_lon = destination_point(point_lat, point_lon, azimuth_deg, distance)
        sample_terrain = terrain_elevation_m(s_lat, s_lon)
        sample_angle = _rad2deg(math.atan2(sample_terrain - point_alt_m, distance))
        if sample_angle > horizon_angle:
            horizon_angle = sample_angle
            peak_elev = sample_terrain
            peak_dist_km = distance / 1000.0
        distance += step_m
    if horizon_angle < -90.0:
        horizon_angle = -90.0
    return horizon_angle, peak_elev, peak_dist_km


def terrain_visibility_metrics(
    sat_lat: float,
    sat_lon: float,
    sat_alt_m: float,
    point_lat: float,
    point_lon: float,
    point_alt_m: float,
) -> dict:
    az, el, rng = az_el_range(point_lat, point_lon, point_alt_m, sat_lat, sat_lon, sat_alt_m)
    if el <= 0.0:
        return {
            "visible": False,
            "azimuth_deg": az,
            "sat_elevation_deg": el,
            "range_m": rng,
            "terrain_horizon_angle_deg": None,
            "terrain_margin_deg": None,
            "blocking_peak_elevation_m": None,
            "blocking_peak_distance_km": None,
        }

    horizon_dist_m = max(30000.0, min(220000.0, rng * 0.35))
    horizon_angle, blocker_elev, blocker_dist = _terrain_horizon_angle_cached(
        round(point_lat, 4),
        round(point_lon, 4),
        round(point_alt_m, 1),
        round(az, 1),
        round(horizon_dist_m / 5000.0) * 5000.0,
    )
    margin_deg = el - horizon_angle
    visible = margin_deg > 0.15
    return {
        "visible": visible,
        "azimuth_deg": az,
        "sat_elevation_deg": el,
        "range_m": rng,
        "terrain_horizon_angle_deg": horizon_angle,
        "terrain_margin_deg": margin_deg,
        "blocking_peak_elevation_m": None if visible else blocker_elev,
        "blocking_peak_distance_km": None if visible else blocker_dist,
    }


def los_visible(
    sat_lat: float,
    sat_lon: float,
    sat_alt_m: float,
    point_lat: float,
    point_lon: float,
    point_alt_m: float,
) -> tuple[bool, float, float, float, float | None, float | None]:
    metrics = terrain_visibility_metrics(
        sat_lat,
        sat_lon,
        sat_alt_m,
        point_lat,
        point_lon,
        point_alt_m,
    )
    return (
        metrics["visible"],
        metrics["azimuth_deg"],
        metrics["sat_elevation_deg"],
        metrics["range_m"],
        metrics["blocking_peak_elevation_m"],
        metrics["blocking_peak_distance_km"],
    )


@lru_cache(maxsize=2_000_000)
def _terrain_horizon_angle_cached(
    point_lat: float,
    point_lon: float,
    point_alt_m: float,
    azimuth_deg: float,
    max_distance_m: float,
) -> tuple[float, float | None, float | None]:
    return terrain_horizon_angle(point_lat, point_lon, point_alt_m, azimuth_deg, max_distance_m)


@dataclass
class GridSpec:
    min_lon: float
    min_lat: float
    max_lon: float
    max_lat: float
    rows: int
    cols: int
    lat_step: float
    lon_step: float


def build_grid(bbox: list[float], grid_m: int) -> GridSpec:
    min_lon, min_lat, max_lon, max_lat = bbox
    mid_lat = (min_lat + max_lat) / 2.0
    lat_step = grid_m / 111320.0
    lon_step = grid_m / max(111320.0 * math.cos(_deg2rad(mid_lat)), 1e-6)
    rows = max(1, int(math.ceil((max_lat - min_lat) / lat_step)))
    cols = max(1, int(math.ceil((max_lon - min_lon) / lon_step)))
    return GridSpec(min_lon, min_lat, max_lon, max_lat, rows, cols, lat_step, lon_step)


def cell_center(spec: GridSpec, row: int, col: int) -> tuple[float, float]:
    lat = spec.min_lat + (row + 0.5) * spec.lat_step
    lon = spec.min_lon + (col + 0.5) * spec.lon_step
    return lat, lon


def cell_polygon(spec: GridSpec, row: int, col: int) -> list[list[float]]:
    min_lat = spec.min_lat + row * spec.lat_step
    max_lat = min_lat + spec.lat_step
    min_lon = spec.min_lon + col * spec.lon_step
    max_lon = min_lon + spec.lon_step
    return [
        [min_lon, min_lat],
        [max_lon, min_lat],
        [max_lon, max_lat],
        [min_lon, max_lat],
        [min_lon, min_lat],
    ]


def fingerprint(payload: ViewshedJobRequest) -> str:
    normalized = json.dumps(
        {
            "payload": payload.model_dump(mode="json"),
            "terrain_mode": TERRAIN_MODE,
            "orbit_mode": ORBIT_MODE,
        },
        sort_keys=True,
    )
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def run_job(
    payload: ViewshedJobRequest,
    set_progress,
) -> dict:
    spec = build_grid(payload.aoi.bbox, payload.sampling.grid_m)

    delta_s = (payload.time_window.end_utc - payload.time_window.start_utc).total_seconds()
    time_steps = int(math.floor(delta_s / payload.sampling.timestep_s)) + 1

    start = payload.time_window.start_utc.astimezone(timezone.utc)
    frames = []
    timeline = []
    cell_points: list[tuple[float, float, float]] = []
    for row in range(spec.rows):
        for col in range(spec.cols):
            c_lat, c_lon = cell_center(spec, row, col)
            cell_points.append((c_lat, c_lon, terrain_elevation_m(c_lat, c_lon)))

    observer_ground = terrain_elevation_m(payload.observer.lat, payload.observer.lon) + payload.observer.height_m
    cpu_count = os.cpu_count() or 1
    requested_workers = payload.options.compute_workers
    worker_count = requested_workers if requested_workers is not None else max(1, min(8, cpu_count - 1))
    row_chunk = max(1, math.ceil(spec.rows / max(1, worker_count * 2)))
    chunk_ranges_list = _chunk_ranges(spec.rows, row_chunk)

    def compute_visible_serial(sat_lat: float, sat_lon: float, sat_alt: float) -> list[int]:
        visible_indexes: list[int] = []
        for idx, (c_lat, c_lon, point_elev) in enumerate(cell_points):
            visible, *_ = los_visible(sat_lat, sat_lon, sat_alt, c_lat, c_lon, point_elev)
            if visible:
                visible_indexes.append(idx)
        return visible_indexes

    def compute_visible_parallel(pool: ProcessPoolExecutor, sat_lat: float, sat_lon: float, sat_alt: float) -> list[int]:
        futures = [
            pool.submit(
                _visible_indexes_chunk,
                sat_lat,
                sat_lon,
                sat_alt,
                row_start,
                row_end,
            )
            for row_start, row_end in chunk_ranges_list
        ]
        visible_indexes: list[int] = []
        for future in futures:
            visible_indexes.extend(future.result())
        return visible_indexes

    use_parallel = worker_count > 1 and spec.rows > 1
    pool_context = (
        ProcessPoolExecutor(
            max_workers=worker_count,
            initializer=_init_visible_worker,
            initargs=(cell_points, spec.cols),
        )
        if use_parallel
        else None
    )
    try:
        for idx in range(time_steps):
            t_seconds = idx * payload.sampling.timestep_s
            timestamp = start.timestamp() + t_seconds
            iso_time = datetime.fromtimestamp(timestamp, tz=timezone.utc).isoformat().replace("+00:00", "Z")
            sat_lat, sat_lon, sat_alt = sat_subpoint(
                payload.observer.lat,
                payload.observer.lon,
                payload.tle.line1,
                payload.tle.line2,
                t_seconds,
                absolute_timestamp=timestamp,
            )

            if pool_context is not None:
                visible_indexes = compute_visible_parallel(pool_context, sat_lat, sat_lon, sat_alt)
            else:
                visible_indexes = compute_visible_serial(sat_lat, sat_lon, sat_alt)

            obs_visible, obs_az, obs_el, obs_rng, blocker_elev, blocker_dist = los_visible(
                sat_lat,
                sat_lon,
                sat_alt,
                payload.observer.lat,
                payload.observer.lon,
                observer_ground,
            )

            frames.append(
                {
                    "time_index": idx,
                    "timestamp_utc": iso_time,
                    "sat": {"lat": sat_lat, "lon": sat_lon, "alt_m": sat_alt},
                    "visible_indexes": visible_indexes,
                    "observer": {
                        "in_viewshed": obs_visible,
                        "azimuth_deg": round(obs_az, 3),
                        "elevation_deg": round(obs_el, 3),
                        "range_km": round(obs_rng / 1000.0, 3),
                        "blocking_peak_elevation_m": None if blocker_elev is None else round(blocker_elev, 2),
                        "blocking_peak_distance_km": None if blocker_dist is None else round(blocker_dist, 3),
                    },
                }
            )
            timeline.append(
                {
                    "time_index": idx,
                    "time_utc": iso_time,
                    "observer_in_viewshed": obs_visible,
                    "visible_cells": len(visible_indexes),
                }
            )

            progress = int(((idx + 1) / time_steps) * 100)
            set_progress(progress, idx + 1, time_steps)
    finally:
        if pool_context is not None:
            pool_context.shutdown(wait=True)

    return {
        "orbit_mode": ORBIT_MODE,
        "grid": {
            "min_lon": spec.min_lon,
            "min_lat": spec.min_lat,
            "max_lon": spec.max_lon,
            "max_lat": spec.max_lat,
            "rows": spec.rows,
            "cols": spec.cols,
            "lat_step": spec.lat_step,
            "lon_step": spec.lon_step,
        },
        "timeline": timeline,
        "frames": frames,
    }


def _visible_indexes_chunk(
    sat_lat: float,
    sat_lon: float,
    sat_alt: float,
    row_start: int,
    row_end: int,
) -> list[int]:
    if _PROCESS_CELL_POINTS is None:
        return []

    visible_indexes: list[int] = []
    start_idx = row_start * _PROCESS_COLS
    end_idx = row_end * _PROCESS_COLS
    for idx in range(start_idx, end_idx):
        c_lat, c_lon, point_elev = _PROCESS_CELL_POINTS[idx]
        visible, *_ = los_visible(sat_lat, sat_lon, sat_alt, c_lat, c_lon, point_elev)
        if visible:
            visible_indexes.append(idx)
    return visible_indexes


def _chunk_ranges(total_rows: int, row_chunk: int) -> list[tuple[int, int]]:
    chunks = []
    row_start = 0
    while row_start < total_rows:
        row_end = min(total_rows, row_start + row_chunk)
        chunks.append((row_start, row_end))
        row_start = row_end
    return chunks


def _init_visible_worker(cell_points: list[tuple[float, float, float]], cols: int) -> None:
    global _PROCESS_CELL_POINTS, _PROCESS_COLS
    _PROCESS_CELL_POINTS = cell_points
    _PROCESS_COLS = cols
