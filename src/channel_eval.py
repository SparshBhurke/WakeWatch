"""Paired, date-held-out estimates with cluster bootstrap uncertainty."""

import argparse
import hashlib
import json
from collections import defaultdict
from pathlib import Path

import numpy as np
import torch
from scipy import ndimage as ndi

from .acquire import dump
from .adapt import OUT, RELEASE, chip_file, fingerprint, read_chip
from .channel import inventory
from .dataset import TRAIN
from .evaluate import Stats
from .model import load_model

REPORT = Path("reports/channel-v2")
GOALS = {"dice": 0.60, "event_precision": 0.75}


def predict_batch(model, x, flips=False):
    """Average in the input orientation so every output pixel stays registered."""
    p = model(x)[:, 0].sigmoid()
    if flips:
        for axes in [(-1,), (-2,), (-2, -1)]:
            p += model(x.flip(axes))[:, 0].sigmoid().flip(axes)
        p /= 4
    return p


def clean(prob, valid, threshold):
    """Discard small and compact returns. Preserve the outline of each surviving component."""
    labels, _ = ndi.label((prob >= threshold) & valid, np.ones((3, 3)))
    filtered = prob.copy()
    for i, box in enumerate(ndi.find_objects(labels), 1):
        roi = labels[box] == i
        reject = roi.sum() < 180 or max(roi.shape) < 35
        if not reject:
            small, large = np.linalg.eigvalsh(np.cov(np.argwhere(roi).T))
            reject = large < 4 * small
        if reject:
            filtered[box][roi] = 0
    return filtered


def counts(stats):
    return [stats.tp, stats.pos, stats.lab, stats.hit, stats.pred, stats.obj]


def uncertainty(by_day, reps=2000):
    """Resample complete days identically across both models, retaining all chips."""
    keys = sorted(by_day)
    a = np.array([counts(by_day[d]) for d in keys], dtype=float)
    rng = np.random.default_rng(41)
    boot = a[rng.integers(0, len(keys), (reps, len(keys)))].sum(axis=1)
    tp, pos, lab, hit, pred, obj = boot.T

    def ratio(x, y):
        keep = y > 0
        z = x[keep] / y[keep]
        return dict(
            defined=len(z),
            bounds=np.round(np.percentile(z, [2.5, 97.5]), 4).tolist() if len(z) else None,
        )

    return {"draws": reps, "dice": ratio(2 * tp, pos + lab), "event_precision": ratio(hit, pred)}


def describe(rows):
    return dict(
        chips=len(rows),
        days=len({r["day"] for r in rows}),
        positives=sum(int(r["positive"]) for r in rows),
        negatives=sum(int(not r["positive"]) for r in rows),
    )


@torch.inference_mode()
def score(weights, rows, mode=None, flips=False, cleanup=False, export=None):
    device = "cuda" if torch.cuda.is_available() else "cpu"
    meta = torch.load(weights, map_location="cpu", weights_only=True)
    if meta.get("digest") and meta["digest"] != fingerprint():
        raise ValueError("Dataset changed since training")
    selected = mode or meta.get("config", {}).get("input", "release")
    epoch = meta.get("epoch")
    del meta
    model, limits, threshold = load_model(weights, device)
    total = Stats()
    days, orbit, year = defaultdict(Stats), defaultdict(Stats), defaultdict(Stats)
    false_events = negative_pixels = 0
    details = []
    for i in range(0, len(rows), 4):
        batch = rows[i : i + 4]
        pairs = [read_chip(r.get("path") or chip_file(r), limits, selected) for r in batch]
        pred = (
            predict_batch(model, torch.stack([z[0] for z in pairs]).to(device), flips).cpu().numpy()
        )
        for r, p, (_, mask) in zip(batch, pred, pairs, strict=True):
            m = mask.numpy()
            if cleanup:
                p = clean(p, m != 255, threshold)
            if export:
                export(r, p, m, threshold)
            one = Stats()
            one.add(p, m, threshold)
            for group in (total, days[r["day"]], orbit[r["orbit"]], year[r["day"][:4]]):
                for attr in ("tp", "pos", "lab", "hit", "pred", "obj", "n", "total"):
                    setattr(group, attr, getattr(group, attr) + getattr(one, attr))
                group.hist += one.hist
            if not np.any(m == 1):
                negative_pixels += one.total
                false_events += one.pred
            details.append(
                dict(
                    id=r["id"],
                    day=r["day"],
                    tp=one.tp,
                    predicted=one.pos,
                    labeled=one.lab,
                    event_hits=one.hit,
                    predicted_events=one.pred,
                    events=one.obj,
                )
            )
    values = total.compute()
    negative_area = negative_pixels * 1e-4
    return dict(
        epoch=epoch,
        input=selected,
        threshold=threshold,
        flips=flips,
        cleanup=cleanup,
        overall=values,
        passed={k: values[k] >= v for k, v in GOALS.items()},
        days=len(days),
        bootstrap95=uncertainty(days),
        negative_area_km2=negative_area,
        false_events=false_events,
        false_events_per_100_km2=100 * false_events / negative_area if negative_area else None,
        by_year={k: v.compute() for k, v in year.items()},
        by_orbit={k: v.compute() for k, v in orbit.items()},
        by_day={k: v.compute() for k, v in days.items()},
        chips=details,
    )


def compare(weights=OUT / "best.pt", split="val", output=REPORT, legacy=False):
    torch.set_num_threads(4)
    all_rows = inventory()
    rows = [r for r in all_rows if r["split"] == split]
    results = dict(
        fingerprint=fingerprint(),
        goals=GOALS,
        split=split,
        groups={
            s: describe([r for r in all_rows if r["split"] == s]) for s in ("train", "val", "test")
        },
    )
    for name, w, mode in [
        ("release", RELEASE, "release"),
        ("contrast_only", RELEASE, "chip_percentiles"),
        ("adapted", weights, None),
    ]:
        v = score(w, rows, mode)
        v["sha256"] = hashlib.sha256(w.read_bytes()).hexdigest()
        results[name] = v
        print(name, v["overall"], flush=True)
    dump(output / (split + ".json"), results)
    if legacy:
        for sample in ("public", "local"):
            old = json.loads((TRAIN / (sample + ".json")).read_text())
            legacy_rows = [
                dict(r, id=r["key"], path=TRAIN / (r["key"] + ".npz"))
                for r in old
                if r["split"] == "test"
            ]
            result = score(weights, legacy_rows)
            print(sample, result["overall"], flush=True)
            dump(output / (sample + "-transfer.json"), result)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--weights", type=Path, default=OUT / "best.pt")
    p.add_argument("--output", type=Path, default=REPORT)
    p.add_argument("--split", choices=["val", "test"], default="val")
    p.add_argument("--legacy", action="store_true")
    compare(**vars(p.parse_args()))
