"""Rebuild the reviewed Channel Islands benchmark without changing the demo or pilot."""

import argparse
import json
from collections import Counter
from pathlib import Path
from xml.etree import ElementTree as ET

import numpy as np
from affine import Affine
from PIL import Image
from rasterio.features import rasterize
from shapely.geometry import mapping

from .acquire import dump
from .dataset import TRAIN, cvat
from .features import channels
from .prepare import coast, display
from .survey import ROOT, fetch, run, scenes

BASE = Path("data/annotations")
MANIFEST = BASE / "channel-v2.json"
XML = BASE / "channel-v2.xml"
DATA = TRAIN / "channel-v2"
CHIPS = ROOT / "chips"
SPLITS = ("train", "val", "test")


def inventory(manifest=MANIFEST, xml=XML):
    rows = json.loads(manifest.read_text())
    days = {}
    keys = set()
    items = {Path(row.get("name")).stem: row for row in ET.parse(xml).findall("image")}
    for r in rows:
        key = r["id"]
        if key in keys or key not in items or r["split"] not in SPLITS:
            raise ValueError(key)
        keys.add(key)
        if days.setdefault(r["day"], r["split"]) != r["split"]:
            raise ValueError("Date leakage")
        item = items[key]
        if item.find("tag[@label='reviewed']") is None:
            raise ValueError("Unreviewed " + key)
        if r["positive"] != bool(
            [
                p
                for p in item.findall("polygon")
                if p.get("label") in {"kelvin_arm", "turbulent_scar"}
            ]
        ):
            raise ValueError("Label mismatch " + key)
    if keys != items.keys():
        raise ValueError("Unexpected images in XML")
    return rows


def group_split(rows, locked, seed=41):
    """Balance date-grouped wake positives, negatives, orbits and years, without model scores."""
    days, index = np.unique([r["day"] for r in rows], return_inverse=True)
    matrix = np.zeros((len(days), 9))
    for i, r in enumerate(rows):
        matrix[
            index[i],
            [
                int(r["positive"]),
                2 + int(r["orbit"] == "ascending"),
                4 + int(r["day"][:4]) - 2022,
                7,
            ],
        ] += 1
        matrix[index[i], 8] = 1
    rng = np.random.default_rng(seed)
    weights = np.array([0.60, 0.20, 0.20])
    target = weights[:, None] * matrix.sum(axis=0)
    best = np.inf
    fixed = {i: SPLITS.index(locked[d]) for i, d in enumerate(days) if d in locked}
    for _ in range(4000):
        assignment = rng.choice(3, len(days), p=weights)
        for i, s in fixed.items():
            assignment[i] = s
        actual = np.eye(3)[assignment].T @ matrix
        if np.any(actual[:, :2] < 1):
            continue
        error = ((actual - target) / np.maximum(target, 1)) ** 2
        score = np.sum(error * [3, 6, 1, 1, 1, 1, 1, 1, 1])
        if score < best:
            best = score
            result = {d: SPLITS[s] for d, s in zip(days, assignment)}
    if not np.isfinite(best):
        raise ValueError("Need more independently labeled dates")
    return result


def collect(r, band):
    with np.load(ROOT / band / (r["id"] + ".npz")) as raw:
        x, y = r["offset"]
        transform = Affine(*raw["tf"]) @ Affine.translation(x, y)
        if not np.allclose(tuple(transform)[:6], r["transform"], rtol=0, atol=1e-5):
            raise ValueError(f"Georeference mismatch for {r['id']}")
        return raw["db"][y : y + 512, x : x + 512].astype("float32"), transform


def prepare(rows, workers=5, download=True):
    lookup = scenes()
    if download:
        tasks = [
            (r["id"], lookup[r["id"].split("_")[0]], r["target"], band)
            for r in rows
            for band in ("vv", "vh")
            if not (ROOT / band / (r["id"] + ".npz")).exists()
        ]
        run(tasks, fetch, workers)
    CHIPS.mkdir(exist_ok=True, parents=True)
    land = mapping(coast())
    for r in rows:
        name = r["id"]
        scene = lookup[name.split("_")[0]]
        if scene["scene"] != r["scene"] or scene["utc"][:10] != r["day"]:
            raise ValueError("Scene mismatch")
        vv, tf = collect(r, "vv")
        vh, _ = collect(r, "vh")
        valid = (vv > -75) & (vh > -75) & (vv < 60) & (vh < 60)
        valid &= ~rasterize([(land, 1)], out_shape=(512, 512), transform=tf).astype(bool)
        if valid.mean() < 0.9:
            raise ValueError(f"Insufficient valid water in {name}")
        dump(CHIPS / (name + ".json"), dict(r, utc=scene["utc"], epsg=32611))
        np.savez(
            CHIPS / (name + ".npz"), valid=valid, raw=channels(vv, vh, valid).astype("float16")
        )
        Image.fromarray(display(vv, valid)).save(CHIPS / (name + ".png"))
    imported = cvat(XML, CHIPS, DATA)
    for item, r in zip(imported, rows, strict=True):
        assert item["key"] == "local/" + r["id"]
        with np.load(DATA / (item["key"] + ".npz")) as data:
            assert bool((data["mask"] == 1).any()) == r["positive"]
    print(Counter((r["split"], r["positive"]) for r in rows))


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--workers", type=int, default=5)
    p.add_argument("--offline", action="store_true")
    args = p.parse_args()
    prepare(inventory(), workers=args.workers, download=not args.offline)
