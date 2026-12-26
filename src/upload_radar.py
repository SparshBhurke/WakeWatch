"""Bounded, numeric radar input for the Space. No user files are opened by GDAL."""

import base64
import io
import json

import numpy as np
from affine import Affine
from PIL import Image
from rasterio.features import rasterize
from rasterio.transform import array_bounds, from_bounds
from rasterio.warp import Resampling, reproject, transform_bounds
from scipy.ndimage import gaussian_filter

from .features import channels, vv_channels
from .inference import segment, wake_features

MAX_SIDE = 1024


def validate_window(window):
    if not isinstance(window, dict) or set(window) - {"product"} != {
        "width",
        "height",
        "epsg",
        "bounds",
        "pixels",
        "orbit",
    }:
        raise ValueError("Invalid radar window.")
    if window.get("product", "auto") not in ("auto", "rtc", "copernicus", "gee"):
        raise ValueError("Unknown product.")
    w, h, epsg = (window[k] for k in ("width", "height", "epsg"))
    if (
        not all(type(v) is int for v in (w, h, epsg))
        or not 128 <= min(w, h) <= max(w, h) <= MAX_SIDE
    ):
        raise ValueError("Choose a radar window between 128 and 1024 pixels per side.")
    if not (epsg in (4326, 3857) or 32601 <= epsg <= 32660 or 32701 <= epsg <= 32760):
        raise ValueError("Use WGS84, Web Mercator or a WGS84 UTM grid.")
    box = window["bounds"]
    if (
        not isinstance(box, list)
        or len(box) != 4
        or not all(type(x) in (float, int) and abs(x) < 3e7 for x in box)
    ):
        raise ValueError("Missing or invalid georeferencing.")
    if not (box[0] < box[2] and box[1] < box[3]) or window["orbit"] not in (
        "ascending",
        "descending",
        "unknown",
    ):
        raise ValueError("Invalid coordinates or orbit.")
    data = window["pixels"]
    if not isinstance(data, str) or len(data) != 4 * ((w * h * 4 + 2) // 3):
        raise ValueError("Incomplete VV/VH samples.")


def metric_grid(window):
    epsg = window["epsg"]
    w, h = window["width"], window["height"]
    box = window["bounds"]
    x0, y0, x1, y1 = transform_bounds(epsg, 4326, *box)
    if not (-180 <= x0 < x1 <= 180 and -79.9 <= y0 < y1 <= 83.9 and x1 - x0 < 1 and y1 - y0 < 0.3):
        raise ValueError("Choose a smaller, georeferenced window away from the poles or date line.")
    lon, lat = (x0 + x1) / 2, (y0 + y1) / 2
    target = (32600 if lat >= 0 else 32700) + int((lon + 180) // 6) + 1
    local = -120.1 <= lon <= -119.2 and 33.92 <= lat <= 34.32
    if local:
        target = 32611
    left, bottom, right, top = transform_bounds(epsg, target, *box)
    width, height = round((right - left) / 10), round((top - bottom) / 10)
    if not (
        0.5 * w <= width <= 2.1 * w and 0.5 * h <= height <= 2.1 * h and max(width, height) <= 1536
    ):
        raise ValueError("Use radar near 10 m spacing and a window no wider or taller than 15 km.")
    return target, Affine(10, 0, left, 0, -10, top), (height, width), local


def read_window(window, root):
    validate_window(window)
    epsg, tf, shape, local = metric_grid(window)
    raw = base64.b64decode(window["pixels"], validate=True)
    a = np.frombuffer(raw, dtype="<i2").reshape(2, window["height"], window["width"])
    db = a.astype("float32") / 100
    db[(a <= -7500) | (a >= 6000)] = -9999
    # Some dB exporters write an entire placeholder VH channel of zeros.
    # Individual zero dB measurements within a real channel remain valid.
    if not np.any((db[1] != -9999) & (db[1] != 0)):
        db[1].fill(-9999)
    vv, vh = db > -75
    joint = vv & vh
    quality = dict(
        product=window.get("product", "auto"),
        pixels=vv.size,
        vv_pixels=int(vv.sum()),
        paired_pixels=int(joint.sum()),
        vh_pixels=int(vh.sum()),
    )
    source = from_bounds(*window["bounds"], window["width"], window["height"])
    if not (epsg == window["epsg"] and source.almost_equals(tf)):
        out = np.empty((2, *shape), "float32")
        # GDAL multi-band warps can interpolate invalid values across VH gaps.
        for band in (0, 1):
            reproject(
                db[band],
                out[band],
                src_transform=source,
                src_crs=window["epsg"],
                src_nodata=-9999,
                dst_transform=tf,
                dst_crs=epsg,
                dst_nodata=-9999,
                resampling=Resampling.bilinear,
            )
        db = out
    valid = db[0] > -75
    if local:
        coast = json.loads((root / "shoreline.json").read_text())
        valid &= ~rasterize([(coast, 1)], out_shape=shape, transform=tf).astype(bool)
    if valid.mean() < 0.10:
        raise ValueError("Too few valid SAR pixels. Check units, shoreline and nodata.")
    quality.update(grid_pixels=valid.size, analyzed_pixels=int(valid.sum()))
    tile = dict(
        epsg=epsg,
        transform=list(tf)[:6],
        orbit=window["orbit"],
        shape=list(shape),
        coast_mask=local,
        quality=quality,
    )
    return db, valid, tile


def preview(db, valid, tile, scores=None):
    h, w = valid.shape
    tf = Affine(*tile["transform"])
    box = transform_bounds(tile["epsg"], 3857, *array_bounds(h, w, tf))
    scale = 600 / max(box[2] - box[0], box[3] - box[1])
    width, height = [max(1, round((box[i + 2] - box[i]) * scale)) for i in (0, 1)]
    if scores is None:
        vv = gaussian_filter(np.where(valid, db[0], np.median(db[0][valid])), 0.78)
        lo, hi = np.percentile(vv[valid], [1, 99.5])
        values = (vv - lo) / max(hi - lo, 1)
    else:
        values = scores
    source = np.where(valid, 1 + np.clip(values, 0, 1) * 254, 0).astype("uint8")
    img = np.zeros((height, width), "uint8")
    reproject(
        source,
        img,
        src_transform=tf,
        src_crs=tile["epsg"],
        src_nodata=0,
        dst_transform=from_bounds(*box, width, height),
        dst_crs=3857,
        dst_nodata=0,
        resampling=Resampling.bilinear,
    )
    colors = np.array([[5, 18, 31], [27, 61, 82], [75, 120, 138], [161, 201, 209], [244, 252, 251]])
    rgba = np.dstack(
        [np.interp(img, [1, 80, 140, 200, 255], c) for c in colors.T] + [(img > 0) * 255]
    ).astype("uint8")
    if scores is not None:
        # Absolute scale. Never stretch a noise-only scene to full confidence.
        ramp = np.array(
            [
                [21, 198, 222, 0],
                [21, 198, 222, 132],
                [255, 195, 64, 199],
                [255, 61, 111, 245],
            ]
        )
        rgba = np.dstack([np.interp(img, [1, 52, 128, 255], c) for c in ramp.T]).astype("uint8")
    buf = io.BytesIO()
    Image.fromarray(rgba).save(buf, format="WEBP", quality=87)
    return list(transform_bounds(3857, 4326, *box)), base64.b64encode(buf.getvalue()).decode(
        "ascii"
    )


def select_input(db, valid, quality, limits):
    """Base the routing decision on observed coverage before and after warping."""
    paired = valid & (db[1] > -75)
    coverage = min(
        quality["paired_pixels"] / max(1, quality["vv_pixels"]),
        paired.sum() / valid.sum(),
    )
    low = float((db[1, paired] < limits[2][0]).mean()) if paired.any() else None
    quality["vh_below_floor_fraction"] = low
    if not paired.any():
        reason = "missing_vh"
    elif coverage < 0.90:
        reason = "sparse_vh"
    elif low >= 0.5:
        reason = "weak_vh"
    else:
        reason = "dual"
    quality["reason"] = reason
    if reason != "dual":
        quality.update(normalization="vv_window_percentiles", vh_filled_pixels=0)
        return vv_channels(db[0], valid)
    # Only isolated holes in a usable VH band get the observed water median.
    quality["vh_filled_pixels"] = int((valid & ~paired).sum())
    vh = np.where(paired, db[1], np.median(db[1, paired]))
    return channels(db[0], vh, valid)


def predict_window(engine, window):
    db, valid, tile = read_window(window, engine.root)
    bounds, image = preview(db, valid, tile)
    h, w = valid.shape
    pad = ((0, max(0, 512 - h)), (0, max(0, 512 - w)))
    mask = np.pad(valid, pad)
    quality = tile.pop("quality")
    raw = select_input(db, valid, quality, engine.limits)
    if quality["reason"] != "dual":
        net, limits, threshold = engine.vv_model()
        model = "WakeWatch Mumbai VV v1 (experimental)"
    else:
        net, limits, threshold = engine.net, engine.limits, engine.threshold
        model = "WakeWatch U-Net v1"
        if quality["product"] in ("copernicus", "gee"):
            limits = np.percentile(raw[:, valid], [1, 99], axis=1).T
            quality["normalization"] = "dual_window_percentiles"
        else:
            quality["normalization"] = "dual_release"
    raw = np.pad(raw, ((0, 0), *pad))
    prob = segment(net, engine.device, raw, mask, limits)[:h, :w]
    quality.update(
        peak_score=round(float(prob.max()), 6),
        above_threshold=int(((prob >= threshold) & valid).sum()),
    )
    _, heatmap = preview(db, valid, tile, prob)
    area = engine.area if tile["epsg"] == 32611 else None
    features = wake_features(prob, db, valid, tile, area, threshold, diagnostics=quality)
    return dict(
        type="FeatureCollection",
        tile_id="upload",
        features=features,
        model=model,
        threshold=threshold,
        quality=quality,
        heatmap=heatmap,
        bounds=bounds,
        preview=image,
        grid=tile,
    )
