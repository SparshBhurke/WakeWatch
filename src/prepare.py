"""Build masked research patches and lightweight map previews from VV/VH dB rasters."""

import argparse
import json
from functools import lru_cache
from pathlib import Path

import numpy as np
import rasterio
from PIL import Image
from pyproj import Transformer
from rasterio.features import rasterize
from rasterio.warp import (
    Resampling,
    calculate_default_transform,
    reproject,
    transform_bounds,
)
from rasterio.windows import Window
from scipy.ndimage import gaussian_filter
from shapely.geometry import box, mapping, shape
from shapely.ops import transform, unary_union

from .acquire import BOX, BUNDLE, CACHE, download, dump
from .features import channels, windows


@lru_cache
def coast(buffer=200):
    import shapefile

    path = CACHE / "gshhg.zip"
    download(
        "https://github.com/GenericMappingTools/gshhg-gmt/releases/download/2.3.7/gshhg-shp-2.3.7.zip",
        path,
    )
    reader = shapefile.Reader(str(path) + "/GSHHS_shp/f/GSHHS_f_L1.shp")
    extent = box(*BOX).buffer(0.25)
    polygons = []
    for s in reader.iterShapes(bbox=extent.bounds):
        if s.points:
            poly = shape(s.__geo_interface__).intersection(extent)
            if not poly.is_empty:
                polygons.append(poly)
    if not polygons:
        raise RuntimeError("No land in shoreline extract")
    proj = Transformer.from_crs(4326, 32611, always_xy=True)
    return transform(proj.transform, unary_union(polygons)).buffer(buffer)


def depth(bounds):
    path = CACHE / "etopo.tif"
    if not path.exists() or bounds[0] < -120:
        return None
    with rasterio.open(path) as dem:
        w = dem.window(*bounds).round_offsets().round_lengths()
        a = dem.read(1, window=w, masked=True)
        if a.size == 0 or a.count() != a.size or a.max() >= 0:
            return None
        return round(-float(a.max()), 1)


def read(src, w=None):
    if (
        src.crs.to_epsg() != 32611
        or src.res != (10.0, 10.0)
        or src.transform.e >= 0
        or src.count != 2
    ):
        raise ValueError("Expect two VV,VH bands in dB, 10 m north-up EPSG:32611")
    tf = src.window_transform(w) if w else src.transform
    a = src.read(window=w, masked=True).filled(-9999)
    valid = np.isfinite(a).all(0) & (a > -75).all(0) & (a < 60).all(0)
    valid &= ~rasterize([(mapping(coast()), 1)], out_shape=valid.shape, transform=tf).astype(bool)
    return a, valid, tf


def display(vv, valid):
    a = gaussian_filter(np.where(valid, vv, np.median(vv[valid])), 0.78)
    lo, hi = np.percentile(a[valid], [1.0, 99.5])
    return ((a - lo) * 255 / max(hi - lo, 1)).clip(0, 255).astype("uint8")


def preview(src, db, valid, path):
    target, w, h = calculate_default_transform(src.crs, 3857, src.width, src.height, *src.bounds)
    img = np.zeros((h, w), dtype="uint8")
    reproject(
        display(db, valid),
        img,
        src_transform=src.transform,
        src_crs=src.crs,
        dst_transform=target,
        dst_crs=3857,
        resampling=Resampling.bilinear,
    )
    alpha = np.zeros_like(img)
    reproject(
        valid.astype("uint8") * 255,
        alpha,
        src_transform=src.transform,
        src_crs=src.crs,
        dst_transform=target,
        dst_crs=3857,
        resampling=Resampling.nearest,
    )
    # Cyan-tinted contrast stretch for the map. Inference reads the original dB channels.
    colors = np.array([[5, 18, 31], [27, 61, 82], [75, 120, 138], [161, 201, 209], [244, 252, 251]])
    rgb = np.stack([np.interp(img, [0, 80, 140, 200, 255], col) for col in colors.T], axis=-1)
    rgba = np.dstack([rgb, alpha]).astype("uint8")
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(rgba).save(path, quality=87)
    return list(transform_bounds(3857, 4326, *rasterio.transform.array_bounds(h, w, target)))


def prepare(folder, demo=False):
    paths = sorted(folder.glob("*.tif"))
    rows = []
    days = sorted(set(json.loads(p.with_suffix(".json").read_text())["utc"][:10] for p in paths))
    if not days:
        raise ValueError("No scene TIFFs")
    for path in paths:
        m = json.loads(path.with_suffix(".json").read_text())
        index = days.index(m["utc"][:10])
        m["split"] = (
            "train"
            if index < round(len(days) * 0.70)
            else "val"
            if index < round(len(days) * 0.85)
            else "test"
        )
        key = path.stem
        with rasterio.open(path) as src:
            if demo:
                if max(src.shape) > 1536:
                    raise ValueError("Demo input should be a cropped scene")
                a, valid, tf = read(src)
                if valid.mean() < 0.25:
                    continue
                bounds = preview(src, a[0], valid, BUNDLE / "preview" / (key + ".webp"))
                m.update(
                    id=key,
                    bounds=bounds,
                    depth_m=depth(bounds),
                    transform=list(tf)[:6],
                    water_fraction=round(float(valid.mean()), 4),
                    shape=list(src.shape),
                    epsg=32611,
                )
                rows.append(m)
                inputs = Path("data/processed/tiles")
                inputs.mkdir(parents=True, exist_ok=True)
                np.savez_compressed(inputs / (key + ".npz"), db=a.astype("float16"), valid=valid)
            for y, x in windows(src.shape):
                a, valid, tf = read(src, Window(x, y, 512, 512))
                if valid.mean() < 0.5:
                    continue
                chip = Path("data/processed") / f"{key}_{y}_{x}"
                chip.parent.mkdir(exist_ok=True, parents=True)
                raw = channels(*a, valid)
                np.savez(chip.with_suffix(".npz"), valid=valid, raw=raw.astype("float16"))
                dump(
                    chip.with_suffix(".json"),
                    dict(
                        m,
                        transform=list(tf)[:6],
                        epsg=32611,
                        bounds=transform_bounds(
                            src.crs, 4326, *src.window_bounds(Window(x, y, 512, 512))
                        ),
                        shape=[512, 512],
                    ),
                )
                Image.fromarray(display(a[0], valid)).save(chip.with_suffix(".png"))
        print(key, flush=True)
    if demo:
        dump(BUNDLE / "tiles.json", rows)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--folder", type=Path, default=CACHE / "rtc")
    p.add_argument("--demo", action="store_true")
    prepare(**vars(p.parse_args()))
