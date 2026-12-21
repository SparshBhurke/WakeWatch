"""Catalog-driven RTC survey of the Santa Barbara Channel shipping lanes."""

import argparse
import json
import math
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import certifi
import numpy as np
import rasterio
from pyproj import Transformer
from rasterio.windows import Window
from scipy import ndimage as ndi

from .acquire import CACHE, PC, dump, get_json

ROOT = CACHE / "survey"
TO_UTM = Transformer.from_crs(4326, 32611, always_xy=True)
TO_LL = Transformer.from_crs(32611, 4326, always_xy=True)
KEYS = ["2022", "2023", "2024"]


def scenes():
    rows = {}
    for yr in KEYS:
        for s in json.loads(Path(f"data/manifest-{yr}.json").read_text()):
            key = s["start"][:13].replace("-", "").replace(":", "")
            if key in rows:
                raise ValueError(key)
            rows[key] = s
    return rows


def read_window(scene, band, lon, lat, w, h, step=1):
    url = get_json(PC + "/sas/v1/sign", href=scene[band])["href"]
    with rasterio.Env(
        GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR",
        CURL_CA_BUNDLE=certifi.where(),
        GDAL_HTTP_TIMEOUT="60",
        GDAL_HTTP_MAX_RETRY="1",
        GDAL_HTTP_MERGE_CONSECUTIVE_RANGES="YES",
    ):
        with rasterio.open(url) as ds:
            if ds.crs.to_epsg() != 32611 or ds.res != (10, 10):
                raise ValueError("grid")
            r, c = ds.index(*TO_UTM.transform(lon, lat))
            if h == 0:
                h = 1024 if abs(r % 512 - 256) > 95 else 512
            # Read only complete COG blocks at the requested overview resolution.
            chunk = step * 512
            box = Window(
                round((c - w * step / 2) / chunk) * chunk,
                round((r - h * step / 2) / chunk) * chunk,
                w * step,
                h * step,
            )
            image = ds.read(1, window=box, out_shape=(h, w), boundless=True, fill_value=-32768)
            tf = ds.window_transform(box) @ rasterio.Affine.scale(step)
    return image, tf


def targets(key):
    info = json.loads((ROOT / "scouts" / (key + ".json")).read_text())
    accepted = []
    for hit in info["candidates"]:
        x, y = hit["lon"], hit["lat"]
        if abs(hit["offset"]) > 0.047 or hit["peak"] < 1.6 or hit["pixels"] < 2:
            continue
        if any(math.hypot((x - c["lon"]) * 92, (y - c["lat"]) * 111) < 7.5 for c in accepted):
            continue
        accepted.append(hit)
        if len(accepted) == 4:
            break
    # Recurrent stationary returns and fixed lane samples are controls, subject to review.
    if not accepted or int(key[6:8]) % 5 == 0:
        lon, lat = [(-119.402, 34.125), (-119.469, 34.18), (-119.785, 34.185), (-119.6, 34.111)][
            int(key[4:8]) % 4
        ]
        if all(math.hypot((lon - c["lon"]) * 92, (lat - c["lat"]) * 111) >= 7.5 for c in accepted):
            accepted.append(dict(lon=lon, lat=lat, control=True, offset=0))
    return accepted


def wanted(key, hit):
    stationary = abs(hit["lon"] + 119.402) < 0.003 and abs(hit["lat"] - 34.125) < 0.003
    return not stationary or int(key[6:8]) % 5 == 1


def fetch(key, scene, hit, band):
    root = ROOT / band
    root.mkdir(parents=True, exist_ok=True)
    path = root / (key + ".npz")
    if path.exists():
        return
    lon, lat = hit["lon"], hit["lat"]
    a, tf = read_window(scene, band, lon, lat, 1024, 0)
    c, r = ~tf @ TO_UTM.transform(lon, lat)
    sign = 0 if hit.get("control") else (1 if hit["offset"] > 0 else -1)
    x = int(np.clip(round(c) - 256 + sign * 100, 0, 512))
    y = int(np.clip(round(r) - 256 + sign * 24, 0, a.shape[0] - 512))
    mask = np.isfinite(a) & (a > 0)
    db = np.where(mask, 10 * np.log10(np.maximum(a, 1e-9)), -9999).astype("float16")
    with path.with_suffix(".part").open("wb") as f:
        np.savez(f, db=db, tf=tuple(tf)[:6], xy=[x, y], center=[lon, lat])
    path.with_suffix(".part").replace(path)


def extract(workers, band, watch):
    rows = scenes()
    done = set()
    last_progress = time.monotonic()
    while True:
        tasks = []
        for file in sorted((ROOT / "scouts").glob("*.json"), key=lambda f: f.stem[4:]):
            tag = file.stem
            if tag in done:
                continue
            last_progress = time.monotonic()
            for i, hit in enumerate(targets(tag)):
                key = f"{tag}_{i}"
                if not wanted(tag, hit):
                    continue
                if not (ROOT / band / (key + ".npz")).exists():
                    tasks.append((key, rows[tag], hit, band))
            done.add(tag)
        if tasks:
            run(tasks, fetch, workers)
        if not watch or len(done) >= len(rows):
            break
        if not tasks:
            if time.monotonic() - last_progress > 300:
                raise TimeoutError("No new scans in five minutes. Resume the scout command.")
            time.sleep(5)
    if not done:
        raise ValueError("Run the scout command first")


def lane(lon):
    return 34.109 - (lon + 119.48) * 0.238


def scout(key, s):
    path = ROOT / "scouts" / f"{key}.json"
    if path.exists():
        return
    a, tf = read_window(s, "vv", -119.665, 34.14, 2560, 1024, 4)
    valid = (a > 0) & np.isfinite(a)
    labels, _ = ndi.label((a > 0.28) & valid, np.ones((3, 3)))
    candidates = []
    for i, (y, x) in enumerate(ndi.find_objects(labels), 1):
        roi = a[y, x][labels[y, x] == i]
        if roi.size > 140 or roi.max() < 0.52:
            continue
        row, col = (y.start + y.stop) / 2, (x.start + x.stop) / 2
        lon, lat = TO_LL.transform(*(tf @ (col, row)))
        dist = abs(lat - lane(lon))
        if not (-120.13 < lon < -119.18 and dist < 0.075):
            continue
        candidates.append(
            dict(
                lon=round(lon, 6),
                lat=round(lat, 6),
                pixels=len(roi),
                peak=round(float(roi.max()), 3),
                offset=round(lat - lane(lon), 5),
            )
        )
    pending = path.with_suffix(".part")
    dump(
        pending,
        dict(
            key=key,
            candidates=sorted(candidates, key=lambda c: -c["pixels"]),
            water_return=round(float(valid.mean()), 3),
        ),
    )
    pending.replace(path)


def run(tasks, fn, workers):
    def safe(item):
        key = item[0]
        for trial in range(3):
            try:
                fn(*item)
                print(key, "ok", flush=True)
                return
            except Exception as e:
                print(key, type(e).__name__, trial, flush=True)
                time.sleep(1 + trial)
        return key

    with ThreadPoolExecutor(workers) as pool:
        failed = [key for key in pool.map(safe, tasks) if key]
    if failed:
        raise RuntimeError(f"Failed to fetch {len(failed)} windows. Resume to retry {failed[:5]}")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("task", choices=["scout", "vv", "vh"])
    p.add_argument("--watch", action="store_true")
    p.add_argument("--workers", type=int, default=6)
    args = p.parse_args()
    if args.task == "scout":
        run(sorted(scenes().items(), key=lambda kv: kv[0][4:]), scout, args.workers)
    else:
        extract(args.workers, args.task, args.watch)
