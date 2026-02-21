from __future__ import annotations

import math
import os
from functools import lru_cache

try:
    import srtm  # type: ignore
except Exception:  # noqa: BLE001
    srtm = None

EARTH_RADIUS_M = 6371000.0
TERRAIN_MODE = os.getenv("ARCTAN_TERRAIN_MODE", "srtm")
DEFAULT_REFRACTION_COEFF = float(os.getenv("ARCTAN_REFRACTION_COEFF", "0.0"))
HIGH_DETAIL_SAMPLE_STEP_M = float(os.getenv("ARCTAN_SAMPLE_STEP_M", "90.0"))
_SRTM_DATA = None


def _deg2rad(value: float) -> float:
    return value * math.pi / 180.0


def _rad2deg(value: float) -> float:
    return value * 180.0 / math.pi


def _wrap_lon(lon: float) -> float:
    return ((lon + 180.0) % 360.0) - 180.0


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


def great_circle_distance_m(lat1_deg: float, lon1_deg: float, lat2_deg: float, lon2_deg: float) -> float:
    lat1 = _deg2rad(lat1_deg)
    lon1 = _deg2rad(lon1_deg)
    lat2 = _deg2rad(lat2_deg)
    lon2 = _deg2rad(lon2_deg)
    d_lat = lat2 - lat1
    d_lon = lon2 - lon1
    sin_dlat = math.sin(d_lat * 0.5)
    sin_dlon = math.sin(d_lon * 0.5)
    a = sin_dlat * sin_dlat + math.cos(lat1) * math.cos(lat2) * sin_dlon * sin_dlon
    return 2.0 * EARTH_RADIUS_M * math.atan2(math.sqrt(a), math.sqrt(max(0.0, 1.0 - a)))


def initial_bearing_deg(lat1_deg: float, lon1_deg: float, lat2_deg: float, lon2_deg: float) -> float:
    lat1 = _deg2rad(lat1_deg)
    lat2 = _deg2rad(lat2_deg)
    d_lon = _deg2rad(lon2_deg - lon1_deg)
    y = math.sin(d_lon) * math.cos(lat2)
    x = math.cos(lat1) * math.sin(lat2) - math.sin(lat1) * math.cos(lat2) * math.cos(d_lon)
    return (_rad2deg(math.atan2(y, x)) + 360.0) % 360.0


def _curvature_drop_m(distance_m: float, refraction_coeff: float = 0.0) -> float:
    effective_radius = EARTH_RADIUS_M / max(1e-6, 1.0 - refraction_coeff)
    return (distance_m * distance_m) / (2.0 * effective_radius)


def _effective_earth_radius_m(refraction_coeff: float) -> float:
    return EARTH_RADIUS_M / max(1e-6, 1.0 - refraction_coeff)


def physical_horizon_distance_m(observer_alt_m: float, refraction_coeff: float = 0.0) -> float:
    h = max(0.0, observer_alt_m)
    r = _effective_earth_radius_m(refraction_coeff)
    return math.sqrt(max(0.0, (r + h) * (r + h) - (r * r)))


def _trace_ray_samples(
    observer_lat: float,
    observer_lon: float,
    observer_alt_m: float,
    azimuth_deg: float,
    max_distance_m: float,
    sample_step_m: float,
    refraction_coeff: float,
) -> list[dict]:
    max_distance_m = max(1.0, max_distance_m)
    sample_step_m = max(1.0, sample_step_m)
    sample_count = int(math.ceil(max_distance_m / sample_step_m)) + 1
    sample_count = max(2, min(sample_count, 10000))
    real_step_m = max_distance_m / (sample_count - 1)

    samples: list[dict] = []
    running_horizon = -90.0
    for i in range(sample_count):
        distance_m = real_step_m * i
        lat, lon = destination_point(observer_lat, observer_lon, azimuth_deg, distance_m)
        terrain_m = terrain_elevation_m(lat, lon)
        apparent_m = terrain_m - _curvature_drop_m(distance_m, refraction_coeff)
        angle_deg = -90.0 if distance_m <= 0.0 else _rad2deg(math.atan2(apparent_m - observer_alt_m, distance_m))
        running_horizon = max(running_horizon, angle_deg)
        samples.append(
            {
                "distance_m": distance_m,
                "lat": lat,
                "lon": lon,
                "terrain_elevation_m": terrain_m,
                "apparent_elevation_m": apparent_m,
                "elevation_angle_deg": angle_deg,
                "running_horizon_angle_deg": running_horizon,
            }
        )
    return samples


def terrain_horizon_peak(
    point_lat: float,
    point_lon: float,
    point_alt_m: float,
    azimuth_deg: float,
    max_distance_m: float,
    sample_step_m: float,
    refraction_coeff: float = DEFAULT_REFRACTION_COEFF,
) -> tuple[float, float | None, float | None, float | None, float | None]:
    samples = _trace_ray_samples(
        point_lat,
        point_lon,
        point_alt_m,
        azimuth_deg,
        max_distance_m,
        sample_step_m,
        refraction_coeff,
    )
    if not samples:
        horizon_angle = -90.0
        return horizon_angle, None, None, None, None

    final_horizon_angle = max(s["elevation_angle_deg"] for s in samples)
    eps_deg = 0.01
    peak = None
    for s in samples:
        if s["running_horizon_angle_deg"] >= final_horizon_angle - eps_deg:
            peak = s
            break
    if peak is None:
        peak = max(samples, key=lambda s: s["elevation_angle_deg"])
    return (
        peak["elevation_angle_deg"],
        peak["terrain_elevation_m"],
        peak["distance_m"] / 1000.0,
        peak["lat"],
        peak["lon"],
    )


def horizon_splat(
    point_lat: float,
    point_lon: float,
    point_alt_m: float,
    azimuth_step_deg: float,
    refraction_coeff: float = DEFAULT_REFRACTION_COEFF,
) -> dict:
    bins = []
    points = []
    horizon_cap_m = physical_horizon_distance_m(point_alt_m, refraction_coeff)
    max_distance_m = horizon_cap_m
    azimuth = 0.0
    while azimuth < 360.0:
        angle, peak_elev, peak_dist_km, peak_lat, peak_lon = terrain_horizon_peak(
            point_lat,
            point_lon,
            point_alt_m,
            azimuth,
            max_distance_m,
            HIGH_DETAIL_SAMPLE_STEP_M,
            refraction_coeff,
        )
        if peak_dist_km is not None and peak_lat is not None and peak_lon is not None:
            points.append([peak_lon, peak_lat])
        bins.append(
            {
                "azimuth_deg": round(azimuth, 3),
                "terrain_horizon_angle_deg": round(angle, 4),
                "peak_distance_km": None if peak_dist_km is None else round(peak_dist_km, 4),
                "peak_elevation_m": None if peak_elev is None else round(peak_elev, 3),
                "peak_lat": None if peak_lat is None else round(peak_lat, 6),
                "peak_lon": None if peak_lon is None else round(peak_lon, 6),
            }
        )
        azimuth += azimuth_step_deg

    if points and points[0] != points[-1]:
        points.append(points[0])

    peak_bin = max(bins, key=lambda b: b["terrain_horizon_angle_deg"]) if bins else None
    return {
        "observer": {"lat": point_lat, "lon": point_lon, "alt_m": round(point_alt_m, 3)},
        "sampling": {
            "effective_max_distance_km": round(max_distance_m / 1000.0, 5),
            "physical_horizon_km": round(horizon_cap_m / 1000.0, 5),
            "azimuth_step_deg": azimuth_step_deg,
            "sample_step_m": HIGH_DETAIL_SAMPLE_STEP_M,
            "refraction_coeff": refraction_coeff,
            "bins": len(bins),
        },
        "peak": peak_bin,
        "horizon_bins": bins,
        "horizon_splat_geojson": {
            "type": "FeatureCollection",
            "features": [
                {
                    "type": "Feature",
                    "properties": {
                        "kind": "terrain_horizon_splat",
                        "observer_lat": point_lat,
                        "observer_lon": point_lon,
                    },
                    "geometry": {
                        "type": "Polygon",
                        "coordinates": [points],
                    },
                }
            ],
        },
    }


def terrain_profile(
    observer_lat: float,
    observer_lon: float,
    observer_alt_m: float,
    target_lat: float,
    target_lon: float,
    refraction_coeff: float = DEFAULT_REFRACTION_COEFF,
) -> dict:
    requested_distance_m = max(1.0, great_circle_distance_m(observer_lat, observer_lon, target_lat, target_lon))
    bearing_deg = initial_bearing_deg(observer_lat, observer_lon, target_lat, target_lon)
    horizon_cap_m = physical_horizon_distance_m(observer_alt_m, refraction_coeff)
    effective_distance_m = min(requested_distance_m, horizon_cap_m)

    ray_samples = _trace_ray_samples(
        observer_lat,
        observer_lon,
        observer_alt_m,
        bearing_deg,
        effective_distance_m,
        HIGH_DETAIL_SAMPLE_STEP_M,
        refraction_coeff,
    )

    target_lat_eff, target_lon_eff = destination_point(observer_lat, observer_lon, bearing_deg, effective_distance_m)
    target_terrain_m = terrain_elevation_m(target_lat_eff, target_lon_eff)
    target_apparent_m = target_terrain_m - _curvature_drop_m(effective_distance_m, refraction_coeff)

    samples = []
    peak = None
    max_obstruction = None
    first_redline_intersection = None
    for s in ray_samples:
        distance_m = s["distance_m"]
        fraction = 0.0 if effective_distance_m <= 0 else (distance_m / effective_distance_m)
        los_geometric_m = observer_alt_m + (target_terrain_m - observer_alt_m) * fraction
        los_apparent_m = observer_alt_m + (target_apparent_m - observer_alt_m) * fraction
        clearance_m = s["apparent_elevation_m"] - los_apparent_m
        clearance_geometric_m = s["terrain_elevation_m"] - los_geometric_m
        row = {
            "distance_m": round(distance_m, 3),
            "lat": round(s["lat"], 8),
            "lon": round(s["lon"], 8),
            "terrain_elevation_m": round(s["terrain_elevation_m"], 3),
            "apparent_elevation_m": round(s["apparent_elevation_m"], 3),
            "line_of_sight_m": round(los_geometric_m, 3),
            "line_of_sight_apparent_m": round(los_apparent_m, 3),
            "clearance_m": round(clearance_m, 3),
            "clearance_geometric_m": round(clearance_geometric_m, 3),
            "elevation_angle_deg": round(s["elevation_angle_deg"], 5),
            "running_horizon_angle_deg": round(s["running_horizon_angle_deg"], 5),
        }
        samples.append(row)
        if peak is None or row["elevation_angle_deg"] > peak["elevation_angle_deg"]:
            peak = row
        if max_obstruction is None or row["clearance_m"] > max_obstruction["clearance_m"]:
            max_obstruction = row
        if (
            first_redline_intersection is None
            and distance_m >= max(HIGH_DETAIL_SAMPLE_STEP_M, 1.0)
            and row["clearance_m"] >= 0.0
        ):
            first_redline_intersection = row

    return {
        "observer": {
            "lat": round(observer_lat, 8),
            "lon": round(observer_lon, 8),
            "alt_m": round(observer_alt_m, 3),
        },
        "target": {
            "lat": round(target_lat_eff, 8),
            "lon": round(target_lon_eff, 8),
            "terrain_elevation_m": round(target_terrain_m, 3),
            "apparent_elevation_m": round(target_apparent_m, 3),
        },
        "bearing_deg": round(bearing_deg, 5),
        "requested_distance_km": round(requested_distance_m / 1000.0, 5),
        "distance_km": round(effective_distance_m / 1000.0, 5),
        "physical_horizon_km": round(horizon_cap_m / 1000.0, 5),
        "target_within_horizon": requested_distance_m <= horizon_cap_m,
        "sample_step_m": HIGH_DETAIL_SAMPLE_STEP_M,
        "refraction_coeff": refraction_coeff,
        "samples": samples,
        "peak": peak,
        "redline_intersection": first_redline_intersection,
        "max_obstruction": max_obstruction,
    }
