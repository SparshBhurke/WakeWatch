"""Fetch only public VV windows. The Dec 2 user evaluation scene is excluded."""

import argparse
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import certifi
import numpy as np
import rasterio
from pyproj import Transformer
from rasterio.windows import Window

from .acquire import PC, dump, get_json

DATA = Path("data/training/mumbai")
LABELS = Path("data/annotations/mumbai.json")
POINT = (72.80, 18.81)
RESERVED = "2024-12-02"


def scenes(year=2024):
    results = get_json(
        PC + "/stac/v1/search",
        collections="sentinel-1-rtc",
        limit=250,
        bbox="72.799,18.809,72.801,18.811",
        datetime=f"{year}-01-01T00:00:00Z/{year}-12-31T23:59:59Z",
    )
    for item in sorted(results["features"], key=lambda x: x["properties"]["datetime"]):
        p = item["properties"]
        if (
            p["datetime"][:10] != RESERVED
            and p["sar:instrument_mode"] == "IW"
            and p["sar:pixel_spacing_range"] == 10
            and "vv" in item["assets"]
            and "vh" in item["assets"]
        ):
            yield dict(
                day=p["datetime"][:10],
                scene=item["id"],
                utc=p["datetime"],
                orbit=p["sat:orbit_state"],
                url=item["assets"]["vv"]["href"],
            )


def fetch_window(row):
    if row["day"] == RESERVED:
        raise ValueError("Reserved for regression only")
    dest = DATA / (row["day"] + ".npz")
    if dest.exists():
        return
    for _ in range(3):
        try:
            href = get_json(PC + "/sas/v1/sign", href=row["url"])["href"]
            with (
                rasterio.Env(
                    GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR",
                    CURL_CA_BUNDLE=certifi.where(),
                    GDAL_HTTP_TIMEOUT="60",
                ),
                rasterio.open(href) as src,
            ):
                x, y = Transformer.from_crs(4326, src.crs, always_xy=True).transform(*POINT)
                i, j = src.index(x, y)
                win = Window(j - 512, i - 512, 1024, 1024)
                if src.crs.to_epsg() != 32643 or src.res != (10, 10):
                    raise ValueError("Unexpected CRS")
                vv = src.read(1, window=win, masked=True).astype("float32").filled(0)
                if vv.shape != (1024, 1024) or (vv > 0).mean() < 0.9:
                    raise ValueError("Incomplete scene")
                db = np.where(vv > 0, 10 * np.log10(vv.clip(1e-10)), -9999)
                tf = list(src.window_transform(win))[:6]
            np.savez_compressed(dest, vv=db, tf=tf)
            print("ok", row["day"], flush=True)
            return
        except Exception as exc:
            print("retry", row["day"], type(exc).__name__, flush=True)
    raise RuntimeError(row["day"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--year", type=int, default=2024)
    parser.add_argument("--labels", action="store_true")
    args = parser.parse_args()
    rows = json.loads(LABELS.read_text())["scenes"] if args.labels else list(scenes(args.year))
    DATA.mkdir(parents=True, exist_ok=True)
    if not args.labels:
        dump(DATA / f"catalog-{args.year}.json", rows)
    print(len(rows), "acquisitions", flush=True)
    with ThreadPoolExecutor(4) as pool:
        list(pool.map(fetch_window, rows))
