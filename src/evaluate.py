"""Date-held-out segmentation and event diagnostics. No threshold fitting here."""

import argparse
from collections import defaultdict
from pathlib import Path

import numpy as np
import torch
from scipy import ndimage as ndi
from scipy.optimize import linear_sum_assignment
from skimage.draw import line
from skimage.feature import canny
from skimage.transform import probabilistic_hough_line

from .acquire import dump
from .dataset import TRAIN
from .features import normalize
from .model import load_model
from .train import splits


def baseline(a):
    edges = canny(a, sigma=1.5, low_threshold=0.04, high_threshold=0.1)
    b = np.zeros_like(edges)
    for (x0, y0), (x1, y1) in probabilistic_hough_line(
        edges, threshold=20, line_length=52, line_gap=4, rng=41
    ):
        b[line(y0, x0, y1, x1)] = True
    return ndi.binary_dilation(b, iterations=3).astype("float32")


def events(p, y):
    pred, n = ndi.label(p, np.ones((3, 3)))
    true, m = ndi.label(y, np.ones((3, 3)))
    keep = np.flatnonzero(np.bincount(pred.ravel())[1:] >= 45) + 1
    if not len(keep) or not m:
        return 0, len(keep), m
    intersection = np.bincount(
        (pred * (m + 1) + true).ravel(), minlength=(n + 1) * (m + 1)
    ).reshape(n + 1, m + 1)
    both = intersection[keep, 1:]
    union = intersection.sum(1)[keep, None] + intersection.sum(0)[None, 1:] - both
    iou = both / union
    idx = linear_sum_assignment((iou >= 0.25).astype("float64") + iou * 0.001, maximize=True)
    return int((iou[idx] >= 0.25).sum()), len(keep), m


class Stats:
    def __init__(self):
        self.tp = self.pos = self.lab = self.total = self.hit = self.pred = self.obj = self.n = 0
        self.hist = np.zeros((2, 1001))

    def add(self, s, m, threshold):
        k = m != 255
        t = m == 1
        b = (s >= threshold) & k
        self.tp += int((b & t).sum())
        self.pos += int(b.sum())
        self.lab += int(t.sum())
        r = events(b, t)
        self.hit += r[0]
        self.pred += r[1]
        self.obj += r[2]
        self.total += int(k.sum())
        self.n += 1
        idx = np.rint(s * 1000).clip(0, 1000).astype("int32")
        for i in [0, 1]:
            self.hist[i] += np.bincount(idx[k & (t == i)], minlength=1001)

    def compute(self):
        neg, pos = np.cumsum(self.hist[:, ::-1], axis=1)
        pr_auc = float(
            np.sum(self.hist[1, ::-1] * pos / np.maximum(pos + neg, 1)) / max(1, self.lab)
        )
        return dict(
            chips=self.n,
            pixels=self.total,
            iou=self.tp / max(1, self.pos + self.lab - self.tp),
            dice=2 * self.tp / max(1, self.pos + self.lab),
            precision=self.tp / max(1, self.pos),
            recall=self.tp / max(1, self.lab),
            average_precision=pr_auc,
            events=self.obj,
            predicted_events=self.pred,
            event_tp=self.hit,
            event_precision=self.hit / max(1, self.pred),
            event_recall=self.hit / max(1, self.obj),
            event_f1=2 * self.hit / max(1, self.pred + self.obj),
        )


def evaluate(weights, output, local=False):
    torch.set_num_threads(4)
    model, limits, threshold = load_model(weights, "cuda" if torch.cuda.is_available() else "cpu")
    rows = [
        r
        for r in splits(local)
        if r["split"] == "test" and r["key"].startswith("local/" if local else "public/")
    ]
    stats = defaultdict(Stats)
    negative_pixels = negative_chips = false_events = 0
    for r in rows:
        with np.load(TRAIN / (r["key"] + ".npz")) as d:
            m = d["mask"]
            a = normalize(d["raw"].astype("float32"), m != 255, limits)
            b = a.copy()
            b[1] = a[0]
            with torch.inference_mode():
                pred, raw = (
                    model(torch.from_numpy(np.stack([a, b])).to(next(model.parameters()).device))[
                        :, 0
                    ]
                    .sigmoid()
                    .cpu()
                    .numpy()
                )
            for name in ("network", "date_" + r["day"], "orbit_" + r["orbit"]):
                stats[name].add(pred, m, threshold)
            stats["replace_lee_with_unfiltered"].add(raw, m, threshold)
            stats["hough"].add(baseline(a[0]), m, 0.5)
            if local and not np.any(m == 1) and np.any(m != 255):
                negative_chips += 1
                negative_pixels += int(np.count_nonzero(m != 255))
                false_events += events((pred >= threshold) & (m != 255), m == 1)[1]
    values = {k: v.compute() for k, v in stats.items()}
    print(values.get("network"), flush=True)
    report = dict(threshold=threshold, metrics=values)
    if negative_chips:
        # This is per exposure for local, 10 m chips, before tile stitching or line checks.
        area = negative_pixels * 0.0001
        report["reviewed_negatives"] = dict(
            chips=negative_chips,
            valid_km2=area,
            false_events=false_events,
            false_events_per_100_km2=100 * false_events / area,
        )
    dump(output, report)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("weights", type=Path)
    p.add_argument("--output", type=Path, default=Path("reports/evaluation.json"))
    p.add_argument("--local", action="store_true")
    evaluate(**vars(p.parse_args()))
