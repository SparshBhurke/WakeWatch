"""Train a VV-only fallback against provisional, image-interpreted wake traces."""

import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
import torch
from PIL import Image, ImageDraw

from .acquire import dump
from .adapt import RELEASE, chip_file, inventory, train_chips
from .evaluate import Stats
from .features import vv_channels
from .model import load_model
from .mumbai_data import DATA, LABELS, RESERVED

OUT = DATA / "fit"
WEIGHTS = DATA.parent / "mumbai-vv.pt"
REPORT = Path("reports/mumbai-vv.json")
CFG = dict(
    seed=41,
    epochs=32,
    patience=10,
    lr=0.00008,
    batch=4,
    gamma=2,
    alpha=0.8,
    replay_per_epoch=16,
    input="vv-contrast-v1",
    threshold_grid=[i / 20 for i in range(3, 19)],
)


def manifest():
    rows = json.loads(LABELS.read_text())["scenes"]
    days = {RESERVED}
    for r in rows:
        if (
            r["day"] in days
            or r["split"] not in ("train", "val", "test")
            or r["utc"][:10] != r["day"]
        ):
            raise ValueError("Repeated or reserved date")
        days.add(r["day"])
    return rows


def samples(row):
    with np.load(DATA / (row["day"] + ".npz")) as data:
        vv = data["vv"]
    valid = vv > -75
    x = vv_channels(vv, valid)
    target = Image.new("L", (1024, 1024))
    crops = []
    if "trace" in row:
        points = row["trace"]
        ImageDraw.Draw(target).line(
            [tuple(p) for p in points], fill=1, width=row["width"], joint="curve"
        )
        center = (np.min(points, 0) + np.max(points, 0)) // 2
        crops.append(("trace", np.clip(center - 256, 0, 512)))
    if "negative" in row:
        crops.append(("negative", row["negative"]))
    m = np.array(target)
    m[~valid] = 255
    for kind, (left, top) in crops:
        y = slice(top, top + 512)
        x0 = slice(left, left + 512)
        mask = m[y, x0].copy()
        if mask.shape != (512, 512) or (mask == 1).any() != (kind == "trace"):
            raise ValueError(row["day"])
        yield (
            row["day"] + "-" + kind,
            (torch.from_numpy(x[:, y, x0].copy()), torch.from_numpy(mask)),
        )


def fit(resume=False):
    torch.set_num_threads(4)
    torch.manual_seed(CFG["seed"])
    OUT.mkdir(exist_ok=True, parents=True)
    model, _, _ = load_model(RELEASE, "cuda" if torch.cuda.is_available() else "cpu")
    store = {}
    pos, neg, val, replay = [], [], [], []
    blocked = {RESERVED}
    for row in manifest():
        if row["split"] != "train":
            blocked.add(row["day"])
        if row["split"] == "test":
            continue
        for key, pair in samples(row):
            store[key] = pair
            group = val if row["split"] == "val" else pos if key.endswith("trace") else neg
            group.append(key)
    # Replay only training positives, derived solely from the original VV channel.
    for row in inventory():
        if (
            row["split"] != "train"
            or not row["positive"]
            or row["day"].replace("-", "") in {d.replace("-", "") for d in blocked}
        ):
            continue
        with np.load(chip_file(row)) as d:
            m = d["mask"]
            x = vv_channels(d["raw"][0].astype("float32"), m != 255)
        store[row["id"]] = (torch.from_numpy(x), torch.from_numpy(m))
        replay.append(row["id"])
    digest = hashlib.sha256(LABELS.read_bytes().replace(b"\r\n", b"\n")).hexdigest()
    train_chips(CFG, model, [[0, 1]] * 3, pos, neg, val, replay, store, OUT, digest, resume)
    best = torch.load(OUT / "best.pt", map_location="cpu", weights_only=True)
    best["weights"] = {
        k: v.half() if v.is_floating_point() else v for k, v in best["weights"].items()
    }
    torch.save(best, WEIGHTS)


@torch.inference_mode()
def evaluate():
    torch.set_num_threads(4)
    model, _, threshold = load_model(WEIGHTS, "cpu")
    result = {}
    for split in ("val", "test"):
        stats = Stats()
        rows = [r for r in manifest() if r["split"] == split]
        negatives = Stats()
        for r in rows:
            for key, (x, m) in samples(r):
                p = model(x[None])[0, 0].sigmoid().numpy()
                stats.add(p, m.numpy(), threshold)
                if key.endswith("negative"):
                    negatives.add(p, m.numpy(), threshold)
        result[split] = dict(
            dates=len(rows),
            **stats.compute(),
            negative_chips=negatives.n,
            negative_false_events=negatives.pred,
        )
    state = torch.load(WEIGHTS, map_location="cpu", weights_only=True)
    dump(
        REPORT,
        dict(
            model="Mumbai VV v1",
            sha256=hashlib.sha256(WEIGHTS.read_bytes()).hexdigest(),
            labels="Provisional image interpretation, no AIS confirmation",
            threshold=threshold,
            epoch=state["epoch"],
            config=state["config"],
            **result,
        ),
    )
    print(REPORT.read_text())


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--resume", action="store_true")
    p.add_argument("--evaluate", action="store_true")
    args = p.parse_args()
    if args.evaluate:
        evaluate()
    else:
        fit(args.resume)
