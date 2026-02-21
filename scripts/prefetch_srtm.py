from __future__ import annotations

import argparse
import math

import srtm  # type: ignore


def parse_bbox(value: str) -> tuple[float, float, float, float]:
    parts = [float(v.strip()) for v in value.split(",")]
    if len(parts) != 4:
        raise argparse.ArgumentTypeError("bbox must be min_lon,min_lat,max_lon,max_lat")
    min_lon, min_lat, max_lon, max_lat = parts
    if min_lon >= max_lon or min_lat >= max_lat:
        raise argparse.ArgumentTypeError("bbox values are invalid")
    return min_lon, min_lat, max_lon, max_lat


def main() -> None:
    parser = argparse.ArgumentParser(description="Prefetch SRTM terrain tiles to local cache")
    parser.add_argument("--bbox", type=parse_bbox, required=True, help="min_lon,min_lat,max_lon,max_lat")
    args = parser.parse_args()

    min_lon, min_lat, max_lon, max_lat = args.bbox
    data = srtm.get_data()

    lat_start = math.floor(min_lat)
    lat_end = math.ceil(max_lat)
    lon_start = math.floor(min_lon)
    lon_end = math.ceil(max_lon)

    touched = 0
    for lat_i in range(lat_start, lat_end):
        for lon_i in range(lon_start, lon_end):
            sample_lat = max(min(lat_i + 0.5, 89.999), -89.999)
            sample_lon = max(min(lon_i + 0.5, 179.999), -179.999)
            _ = data.get_elevation(sample_lat, sample_lon)
            touched += 1

    print(f"prefetched_srtm_tiles={touched}")
    print("SRTM cache location is managed by srtm.py on this machine")


if __name__ == "__main__":
    main()
