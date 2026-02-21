from __future__ import annotations

import argparse
import math
import pathlib
import urllib.error
import urllib.request


def lon_to_xtile(lon_deg: float, zoom: int) -> int:
    n = 2**zoom
    return int((lon_deg + 180.0) / 360.0 * n)


def lat_to_ytile(lat_deg: float, zoom: int) -> int:
    lat_rad = math.radians(max(-85.0511, min(85.0511, lat_deg)))
    n = 2**zoom
    return int((1.0 - math.asinh(math.tan(lat_rad)) / math.pi) / 2.0 * n)


def parse_bbox(value: str) -> tuple[float, float, float, float]:
    parts = [float(v.strip()) for v in value.split(",")]
    if len(parts) != 4:
        raise argparse.ArgumentTypeError("bbox must be min_lon,min_lat,max_lon,max_lat")
    min_lon, min_lat, max_lon, max_lat = parts
    if min_lon >= max_lon or min_lat >= max_lat:
        raise argparse.ArgumentTypeError("bbox values are invalid")
    return min_lon, min_lat, max_lon, max_lat


def main() -> None:
    parser = argparse.ArgumentParser(description="Prefetch XYZ raster map tiles locally")
    parser.add_argument("--bbox", type=parse_bbox, required=True, help="min_lon,min_lat,max_lon,max_lat")
    parser.add_argument("--min-zoom", type=int, default=6)
    parser.add_argument("--max-zoom", type=int, default=12)
    parser.add_argument("--out-dir", default="data/tiles")
    parser.add_argument(
        "--url-template",
        default="https://tile.opentopomap.org/{z}/{x}/{y}.png",
        help="XYZ URL template",
    )
    args = parser.parse_args()

    out_dir = pathlib.Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    min_lon, min_lat, max_lon, max_lat = args.bbox
    downloaded = 0
    skipped = 0
    failed = 0

    for z in range(args.min_zoom, args.max_zoom + 1):
        x_min = max(0, lon_to_xtile(min_lon, z))
        x_max = min((2**z) - 1, lon_to_xtile(max_lon, z))
        y_min = max(0, lat_to_ytile(max_lat, z))
        y_max = min((2**z) - 1, lat_to_ytile(min_lat, z))

        for x in range(min(x_min, x_max), max(x_min, x_max) + 1):
            for y in range(min(y_min, y_max), max(y_min, y_max) + 1):
                tile_path = out_dir / str(z) / str(x) / f"{y}.png"
                if tile_path.exists():
                    skipped += 1
                    continue

                tile_path.parent.mkdir(parents=True, exist_ok=True)
                url = args.url_template.format(z=z, x=x, y=y)
                try:
                    with urllib.request.urlopen(url, timeout=30) as response:
                        content = response.read()
                    tile_path.write_bytes(content)
                    downloaded += 1
                except (urllib.error.URLError, TimeoutError):
                    failed += 1

        print(f"zoom {z}: done")

    print(f"downloaded={downloaded} skipped={skipped} failed={failed}")


if __name__ == "__main__":
    main()
