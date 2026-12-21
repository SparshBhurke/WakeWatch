"""Validation-only selection of inference settings and georeferenced model review."""

import argparse
import hashlib
import json
from functools import partial
from pathlib import Path

import numpy as np
import rasterio
import torch
from affine import Affine
from PIL import Image, ImageDraw, ImageFont
from scipy import ndimage as ndi

from .acquire import dump
from .adapt import OUT, fingerprint
from .channel import DATA, inventory
from .channel_eval import REPORT, score

DEFAULT_WEIGHTS = OUT / "best.pt"


def select(weights=DEFAULT_WEIGHTS, output=REPORT):
    torch.set_num_threads(4)
    validation = [r for r in inventory() if r["split"] == "val"]
    candidates = []
    for flips, cleanup in [(False, False), (False, True), (True, False), (True, True)]:
        result = score(weights, validation, flips=flips, cleanup=cleanup)
        overall = result["overall"]
        merit = 0.6 * overall["dice"] + 0.4 * overall["event_f1"]
        candidate = dict(flips=flips, cleanup=cleanup, merit=merit, overall=overall)
        candidates.append(candidate)
        print(candidate, flush=True)
    best = max(candidates, key=lambda v: v["merit"])
    decision = dict(
        fingerprint=fingerprint(),
        sha256=hashlib.sha256(weights.read_bytes()).hexdigest(),
        split="val",
        epoch=result["epoch"],
        threshold=result["threshold"],
        candidates=candidates,
        selected=dict(flips=best["flips"], cleanup=best["cleanup"]),
    )
    dump(output / "selection.json", decision)
    return decision


def export_mask(root, row, p, m, threshold):
    root.mkdir(exist_ok=True, parents=True)
    output = np.where(m != 255, (p >= threshold).astype("uint8"), 255).astype("uint8")
    with rasterio.open(
        root / (row["id"] + ".tif"),
        "w",
        driver="GTiff",
        width=512,
        height=512,
        count=1,
        dtype="uint8",
        crs="EPSG:32611",
        transform=Affine(*row["transform"]),
        compress="deflate",
        nodata=255,
    ) as ds:
        ds.write(output, 1)
        ds.set_band_description(1, "Predicted visible wake (binary)")


def chart(root, report, path):
    """Show all positive test chips plus the largest negative false alarms, without cherry-picking hits."""
    records = report["chips"]
    positive = [r for r in records if r["labeled"] > 0]
    negative = sorted(
        [r for r in records if not r["labeled"] and r["predicted"] > 0],
        key=lambda r: -r["predicted"],
    )[:3]
    records = positive + negative
    n = 4
    w, h = 306, 344
    sheet = Image.new("RGB", (n * w + 24, 88 + h * ((len(records) + n - 1) // n)), "#071927")
    draw = ImageDraw.Draw(sheet)

    def font(size):
        for path in ["arial.ttf", "DejaVuSans.ttf", "/System/Library/Fonts/Helvetica.ttc"]:
            try:
                return ImageFont.truetype(path, size)
            except OSError:
                pass
        return ImageFont.load_default(size=size)

    title, txt, small = font(25), font(16), font(14)
    draw.text(
        (20, 12), "Channel Islands   /   Held-out wake segmentation", font=title, fill="white"
    )
    draw.text((21, 49), "Reference", font=txt, fill="#ffba66")
    draw.text((130, 49), "Prediction", font=txt, fill="#48e5ff")
    draw.text((240, 49), "Overlap", font=txt, fill="#f9fffd")
    draw.text(
        (333, 49),
        f"All {len(positive)} positive chips and {len(negative)} largest false-positive areas on negative chips",
        font=txt,
        fill="#acc3d5",
    )
    for j, r in enumerate(records):
        key = r["id"]
        with rasterio.open(root / (key + ".tif")) as ds:
            mask = ds.read(1) == 1
        with np.load(DATA / "local" / (key + ".npz")) as data:
            ref = data["mask"] == 1
            vv = data["raw"][0].astype("float32")
        fine = ndi.gaussian_filter(np.clip(vv, -50, 10), 2)
        anom = fine - 0.72 * ndi.gaussian_filter(fine, 30)
        lo, hi = np.percentile(anom, [1, 99])
        level = (((anom - lo) / max(0.01, hi - lo)).clip(0, 1) * 162 + 12).astype("uint8")
        rgb = np.repeat(level[..., None], 3, axis=2)
        rgb[ref] = [255, 186, 102]
        rgb[mask] = [72, 229, 255]
        rgb[ref & mask] = [249, 255, 253]
        x, y = j % n * w + 18, j // n * h + 81
        sheet.paste(Image.fromarray(rgb).resize((w - 12, w - 12), Image.Resampling.LANCZOS), (x, y))
        draw.text((x + 1, y + w - 5), key, font=small, fill="#c6dbea")
        metric = (
            f"Dice {2 * r['tp'] / max(1, r['predicted'] + r['labeled']):.2f}"
            if r["labeled"]
            else "Negative"
        )
        draw.text((x + w - 15, y + w - 5), metric, font=small, anchor="ra", fill="white")
    sheet.save(path, quality=92, subsampling=0)


def review(weights=DEFAULT_WEIGHTS, output=REPORT):
    torch.set_num_threads(4)
    settings = json.loads((output / "selection.json").read_text())
    if (
        settings["split"] != "val"
        or settings["fingerprint"] != fingerprint()
        or settings["sha256"] != hashlib.sha256(weights.read_bytes()).hexdigest()
    ):
        raise ValueError("Validation decision does not match the supplied weights or data")
    rows = [r for r in inventory() if r["split"] == "test"]
    folder = weights.parent / "masks"
    result = score(weights, rows, **settings["selected"], export=partial(export_mask, folder))
    print(result["overall"])
    dump(output / "review.json", result)
    chart(folder, result, output / "holdout.jpg")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("task", choices=["select", "review"])
    p.add_argument("--weights", type=Path, default=DEFAULT_WEIGHTS)
    p.add_argument("--output", type=Path, default=REPORT)
    args = p.parse_args()
    (select if args.task == "select" else review)(args.weights, args.output)
