"""Fine-tune the public checkpoint on reviewed, date-separated Channel Islands data."""

import argparse
import hashlib
import json
import random
from pathlib import Path

import numpy as np
import torch

from .acquire import dump
from .channel import DATA, MANIFEST, XML, inventory
from .dataset import TRAIN
from .features import normalize
from .model import load_model
from .train import augment, loss

OUT = Path("data/training/channel-v2-model")
RELEASE = Path("data/training/release.pt")
CONFIG = Path("configs/channel-v2.json")


def fingerprint():
    h = hashlib.sha256()
    for p in (MANIFEST, XML):
        h.update(p.read_bytes().replace(b"\r\n", b"\n"))
    return h.hexdigest()


def inputs(raw, valid, limits, mode):
    if mode == "chip_percentiles":
        # Only the current input's water data are used, never another patch or its labels.
        if not valid.any():
            raise ValueError("No valid pixels")
        limits = np.percentile(raw[:, valid], [1, 99], axis=1).T
    elif mode != "release":
        raise ValueError(mode)
    return normalize(raw, valid, limits)


def read_chip(file, limits, mode):
    with np.load(file) as data:
        mask = data["mask"]
        raw = data["raw"].astype("float32")
        x = inputs(raw, mask != 255, limits, mode)
    return torch.from_numpy(x), torch.from_numpy(mask)


def chip_file(r):
    return DATA / "local" / (r["id"] + ".npz")


def epoch_order(positives, negatives, public, replay):
    """One pass over hard negatives, with a balanced number of wake chips."""
    if not positives or not negatives:
        raise ValueError("Both classes required")
    k = min(replay, len(public), len(negatives) // 3)
    pos = positives * (len(negatives) // len(positives) + 1)
    random.shuffle(pos)
    pos = pos[: len(negatives) - k] + random.sample(public, k)
    random.shuffle(pos)
    neg = random.sample(negatives, len(negatives))
    return [key for pair in zip(pos, neg) for key in pair]


def tensors(keys, store, device):
    return tuple(torch.stack([store[k][i] for k in keys]).to(device) for i in [0, 1])


@torch.inference_mode()
def validate(model, device, keys, store, cfg):
    model.eval()
    grid = torch.tensor(cfg["threshold_grid"], device=device)
    counts = torch.zeros(3, len(grid), device=device)
    batch = cfg["batch"]
    for j in range(0, len(keys), batch):
        x, m = tensors(keys[j : j + batch], store, device)
        prob = model(x.contiguous(memory_format=torch.channels_last))[:, 0].sigmoid()
        pred = (prob.unsqueeze(-1) >= grid) & (m.unsqueeze(-1) != 255)
        counts[0] += (pred & (m.unsqueeze(-1) == 1)).sum((0, 1, 2))
        counts[1] += pred.sum((0, 1, 2))
        counts[2] += (m == 1).sum()
    dice = (2 * counts[0]) / (counts[1] + counts[2]).clamp(min=1)
    winner = int(dice.argmax())
    return float(dice[winner]), cfg["threshold_grid"][winner]


def fit(config=CONFIG, out=OUT, init=RELEASE, resume=False):
    cfg = json.loads(config.read_text())
    torch.set_num_threads(4)
    device = "cuda" if torch.cuda.is_available() else "cpu"
    random.seed(cfg["seed"])
    torch.manual_seed(cfg["seed"])
    out.mkdir(exist_ok=True, parents=True)
    model, limits, _ = load_model(init, device)
    table = inventory()
    digest = fingerprint()
    rows = [r for r in table if r["split"] != "test"]
    pos = [r["id"] for r in rows if r["split"] == "train" and r["positive"]]
    neg = [r["id"] for r in rows if r["split"] == "train" and not r["positive"]]
    val = [r["id"] for r in rows if r["split"] == "val"]
    store = {r["id"]: read_chip(chip_file(r), limits, cfg["input"]) for r in rows}
    replay = []
    if cfg["replay_per_epoch"]:
        public = json.loads((TRAIN / "public.json").read_text())
        reserved = {r["day"].replace("-", "") for r in table if r["split"] != "train"}
        pool = [r["key"] for r in public if r["split"] == "train" and r["day"] not in reserved]
        replay = random.sample(pool, min(len(pool), 72))
        for k in replay:
            store[k] = read_chip(TRAIN / (k + ".npz"), limits, cfg["input"])
    train_chips(cfg, model, limits, pos, neg, val, replay, store, out, digest, resume)


def train_chips(cfg, model, limits, pos, neg, val, replay, store, out, digest, resume):
    """Shared training loop. Only validation chips select threshold and epoch."""
    device = next(model.parameters()).device.type
    model.to(memory_format=torch.channels_last)
    optimizer = torch.optim.AdamW(model.parameters(), lr=cfg["lr"])
    scaler = torch.amp.GradScaler("cuda", enabled=device == "cuda")
    print(
        "device",
        device,
        "train",
        len(pos),
        len(neg),
        "validation",
        len(val),
        "replay pool",
        len(replay),
        flush=True,
    )
    history = []
    stale = 0
    best = -1.0
    if resume:
        state = torch.load(out / "resume.pt", map_location="cpu", weights_only=True)
        if state["digest"] != digest or state["config"] != cfg:
            raise ValueError("Incompatible resume data")
        model.load_state_dict(state["weights"])
        optimizer.load_state_dict(state["optimizer"])
        scaler.load_state_dict(state["scaler"])
        history, best, stale = state["history"], state["best"], state["stale"]
        del state
    for epoch in range(len(history), cfg["epochs"]):
        model.train()
        random.seed(cfg["seed"] + epoch)
        torch.manual_seed(cfg["seed"] + epoch)
        order = epoch_order(pos, neg, replay, cfg["replay_per_epoch"])
        total = 0
        for j in range(0, len(order), cfg["batch"]):
            x, m = tensors(order[j : j + cfg["batch"]], store, device)
            x, m = augment(x, m)
            optimizer.zero_grad(set_to_none=True)
            with torch.autocast(device_type=device, enabled=device == "cuda"):
                logits = model(x.contiguous(memory_format=torch.channels_last))[:, 0]
                err = loss(logits, m, cfg["alpha"], cfg["gamma"])
            if not torch.isfinite(err):
                raise ValueError("Nonfinite loss")
            scaler.scale(err).backward()
            scaler.step(optimizer)
            scaler.update()
            total += err.item() * len(x)
        metric, threshold = validate(model, device, val, store, cfg)
        history.append(
            dict(epoch=epoch + 1, loss=total / len(order), val_dice=metric, threshold=threshold)
        )
        dump(out / "history.json", history)
        print(history[-1], flush=True)
        base = dict(
            weights=model.state_dict(),
            limits=limits,
            threshold=threshold,
            digest=digest,
            config=cfg,
            epoch=epoch + 1,
        )
        if metric > best:
            best, stale = metric, 0
            torch.save(base, out / "best.tmp")
            (out / "best.tmp").replace(out / "best.pt")
        else:
            stale += 1
        torch.save(
            dict(
                base,
                optimizer=optimizer.state_dict(),
                scaler=scaler.state_dict(),
                history=history,
                best=best,
                stale=stale,
            ),
            out / "resume.tmp",
        )
        (out / "resume.tmp").replace(out / "resume.pt")
        if stale >= cfg["patience"]:
            break


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--config", type=Path, default=CONFIG)
    p.add_argument("--out", type=Path, default=OUT)
    p.add_argument("--init", type=Path, default=RELEASE)
    p.add_argument("--resume", action="store_true")
    fit(**vars(p.parse_args()))
