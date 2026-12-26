"""Overlap-aware U-Net inference. Geometries are emitted in RFC 7946 order."""

import json
import math
from pathlib import Path

import numpy as np
from affine import Affine
from pyproj import Transformer
from rasterio.features import shapes
from scipy import ndimage as ndi
from shapely.geometry import Point, mapping, shape
from shapely.ops import transform, unary_union
from skimage.morphology import skeletonize
from skimage.transform import probabilistic_hough_line, radon

from .features import channels, normalize, windows
from .physics import speed


def segment(model, device, raw, valid, limits):
    import torch

    a = normalize(raw, valid, limits)
    # Blend tile probabilities before polygonization to avoid duplicate wake events.
    h, w = valid.shape
    total = np.zeros((h, w), np.float32)
    weight = np.zeros_like(total)
    feather = np.outer(np.hanning(512), np.hanning(512)).clip(0.05)
    with torch.inference_mode():
        for y, x in windows(valid.shape):
            box = np.s_[y : y + 512, x : x + 512]
            chip = torch.from_numpy(a[:, box[0], box[1]].copy()).unsqueeze(0)
            p = model(chip.to(device))[0, 0].sigmoid().cpu().numpy()
            total[box] += p * feather
            weight[box] += feather
    return (total / weight) * valid


def angle_of(v):
    return math.degrees(math.atan2(v[1], v[0])) % 180


def separation(a, b):
    return abs((a - b + 90) % 180 - 90)


def line_fit(component, contrast, axis):
    """Measure corroboration in the raw return as well as the network skeleton."""
    lines = probabilistic_hough_line(
        skeletonize(component), threshold=7, line_length=14, line_gap=6, rng=41
    )
    if not lines:
        return None
    v = [np.subtract(b, a) for a, b in lines]
    theta = angle_of(axis)
    if min(separation(theta, angle_of(d)) for d in v) > 32:
        return None
    # Radon angles describe line normals, in image coordinates.
    small = ndi.zoom(np.where(component, contrast, 0), min(1, 160 / max(component.shape)), order=1)
    normal = np.arange(0, 180, 3)
    sino = radon(small, theta=normal, circle=False)
    peak = (90 - normal[np.abs(sino).max(axis=0).argmax()]) % 180
    arms = [angle_of(d) for d in v if 9 < separation(theta, angle_of(d)) < 30]
    angle = None
    for a in arms:
        for b in arms:
            opening = separation(a, b)
            if 22 < opening < 57 and (angle is None or abs(opening - 38.94) < abs(angle - 38.94)):
                angle = opening
    return bool(separation(peak, theta) < 30), round(angle, 1) if angle else None


def wake_features(prob, db, valid, tile, boundary, threshold, size_model=None, diagnostics=None):
    mask = ndi.binary_closing((prob >= threshold) & valid, iterations=2) & valid
    labels, count = ndi.label(mask, np.ones((3, 3)))
    rejected = {}

    def reject(reason):
        rejected[reason] = rejected.get(reason, 0) + 1

    tf = Affine(*tile["transform"])
    epsg = tile["epsg"]
    if (
        tf.a != 10
        or tf.e != -10
        or tf.b
        or tf.d
        or not (32601 <= epsg <= 32660 or 32701 <= epsg <= 32760)
    ):
        raise ValueError("Expect a 10 m UTM north-up grid")
    to_geo = Transformer.from_crs(epsg, 4326, always_xy=True).transform
    vv = db[0]
    contrast = vv - ndi.gaussian_filter(np.where(valid, vv, -20), 8)
    sea = np.median(vv[valid])
    hullmask = (vv > max(-7, sea + 12)) & valid
    hull, n = ndi.label(ndi.binary_dilation(hullmask, iterations=2))
    centers = []
    for i, (yy, xx) in enumerate(ndi.find_objects(hull), 1):
        roi = (hull[yy, xx] == i) & hullmask[yy, xx]
        if roi.sum() >= 10 and max(roi.shape) < 95:
            centers.append(np.argwhere(roi).mean(0)[::-1] + [xx.start, yy.start])
    features = []
    for i, sl in enumerate(ndi.find_objects(labels), 1):
        comp = labels[sl] == i
        if comp.sum() < 45 or max(comp.shape) < 25:
            reject("small")
            continue
        offset = np.array([sl[1].start, sl[0].start])
        xy = np.argwhere(comp)[:, ::-1] + offset
        mu = xy.mean(0)
        eig, vec = np.linalg.eigh(np.cov(xy.T))
        if eig[1] < 4 * eig[0]:
            reject("shape")
            continue
        axis = vec[:, -1]
        fit = line_fit(comp, contrast[sl], axis)
        if not fit:
            reject("line")
            continue
        corroborated, arm = fit
        along = (xy - mu) @ axis
        ends = np.array([mu + axis * z for z in [along.min(), along.max()]])
        nearest = np.array([min([np.linalg.norm(h - p) for h in centers] or [1e6]) for p in ends])
        head = int(nearest.argmin())
        apex = ends[head]
        reliable = bool(nearest.min() <= 105 and nearest.max() - nearest.min() > 12)
        if head:
            axis = -axis
        length = float(np.ptp(along))
        if length < 28:
            reject("short")
            continue
        if not reliable and (
            length < 100 or eig[1] < 15 * eig[0] or not corroborated or prob[sl][comp].mean() < 0.92
        ):
            reject("origin")
            continue
        if not corroborated and (not reliable or nearest.min() > 50):
            reject("contrast")
            continue
        # Measure a curved centreline by medians in 100 m cross-track strips.
        along = (xy - apex) @ axis
        side = np.array([-axis[1], axis[0]])
        crosses = (xy - apex) @ side
        bins = np.arange(0, length, 10)
        shifts = np.array(
            [
                np.median(crosses[(along >= b) & (along < b + 10)])
                if ((along >= b) & (along < b + 10)).any()
                else 0
                for b in bins
            ]
        )
        arc = length + float((np.hypot(10, np.diff(ndi.gaussian_filter1d(shifts, 1))) - 10).sum())
        # Approximate the orbit azimuth at 34 N. A moving hull shifts primarily
        # along the flight line. Intersect with the wake axis only when well conditioned.
        origin = apex.copy()
        method = "mask_end"
        if reliable and tile.get("orbit") in ("ascending", "descending") and epsg == 32611:
            vessel = min(centers, key=lambda c: np.linalg.norm(c - apex))
            flight = np.array([0.22 if tile["orbit"] == "ascending" else -0.22, 1.0])
            matrix = np.column_stack((axis, flight))
            if abs(np.linalg.det(matrix)) > 0.42:
                shift, offset_az = np.linalg.solve(matrix, vessel - apex)
                if abs(shift) <= 85 and abs(offset_az) <= 110:
                    origin = apex + shift * axis
                    method = "wake_azimuth_intersection"
            if not (0 <= origin[0] < valid.shape[1] and 0 <= origin[1] < valid.shape[0]):
                reliable = False
                origin = apex
                method = "mask_end"
        if not (0 <= origin[0] < valid.shape[1] and 0 <= origin[1] < valid.shape[0]):
            reject("edge")
            continue
        X, Y = tf @ tuple(origin + 0.5)
        point = Point(X, Y)
        geom = unary_union(
            [
                shape(g)
                for g, v in shapes(
                    comp.astype("uint8"), mask=comp, transform=tf @ Affine.translation(*offset)
                )
                if v == 1
            ]
        ).simplify(8)
        if geom.is_empty or not geom.is_valid or geom.geom_type not in ("Polygon", "MultiPolygon"):
            reject("polygon")
            continue
        p = dict(
            wake_confidence=round(float(prob[sl][comp].mean()), 3),
            origin=list(to_geo(X, Y)),
            origin_reliable=reliable,
            origin_method=method,
            inside_sanctuary=boundary.covers(point) if boundary is not None else False,
            boundary_uncertain=boundary.boundary.distance(point) < 300
            if boundary is not None
            else False,
            heading_deg=round(math.degrees(math.atan2(-axis[0], axis[1])) % 360, 1)
            if reliable
            else None,
            axis_deg=round(math.degrees(math.atan2(-axis[0], axis[1])) % 180, 1),
            wake_length_m=round(arc * 10),
            width_m=round(len(xy) * 10 / length),
            arm_angle_deg=arm,
            radon_support=corroborated,
            contrast_db=round(float(np.mean(contrast[sl][comp])), 2),
            incidence_deg=tile.get("incidence_deg"),
            speed_estimate_kn=None,
            speed_method=None,
            size_class=None,
            size_confidence=None,
        )
        if reliable and corroborated:
            p.update(speed(vv, apex, axis, length, tile.get("depth_m")) or {})
        if size_model:
            model, keys, names = size_model
            probs = model.predict_proba([[p[k] if p.get(k) is not None else -1 for k in keys]])[0]
            if max(probs) >= 0.65:
                p.update(
                    size_class=names[np.argmax(probs)], size_confidence=round(float(max(probs)), 3)
                )
        features.append(
            dict(type="Feature", geometry=mapping(transform(to_geo, geom)), properties=p)
        )
    features.sort(key=lambda f: f["properties"]["wake_confidence"], reverse=True)
    if diagnostics is not None:
        diagnostics.update(
            components=count, rejected=rejected, truncated=max(0, len(features) - 40)
        )
    return features[:40]


class Engine:
    def __init__(self, root, weights, device):
        from .model import load_model

        self.root = Path(root)
        self.device = device
        self.vv_weights = Path(weights).with_name("mumbai-vv.pt")
        self._vv_model = None
        self.net, self.limits, self.threshold = load_model(weights, device)
        self.tiles = {t["id"]: t for t in json.loads((self.root / "tiles.json").read_text())}
        boundary = json.loads((self.root / "sanctuary.geojson").read_text())
        proj = Transformer.from_crs(4326, 32611, always_xy=True)
        self.area = transform(
            proj.transform, unary_union([shape(f["geometry"]) for f in boundary["features"]])
        )
        self.size_model = None
        if (self.root / "size.joblib").exists():
            import joblib

            self.size_model = joblib.load(self.root / "size.joblib")

    def vv_model(self):
        from .model import load_model

        if self._vv_model is None:
            self._vv_model = load_model(self.vv_weights, self.device)
        return self._vv_model

    def predict(self, tile_id):
        tile = self.tiles[tile_id]
        with np.load(self.root / "tiles" / (tile_id + ".npz")) as data:
            db, valid = data["db"].astype("float32"), data["valid"]
        prob = segment(self.net, self.device, channels(*db, valid), valid, self.limits)
        features = wake_features(prob, db, valid, tile, self.area, self.threshold, self.size_model)
        return {
            "type": "FeatureCollection",
            "tile_id": tile_id,
            "features": features,
            "model": "WakeWatch U-Net v1",
            "threshold": self.threshold,
        }
