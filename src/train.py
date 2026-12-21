"""Date-disjoint transfer training. Checkpoint the optimizer after each epoch."""

import argparse
import json
import random
from pathlib import Path

import numpy as np
import torch
import torch.nn.functional as F

from .acquire import dump
from .dataset import TRAIN
from .features import normalize
from .model import unet


def loss(logit, mask, alpha=0.8, gamma=2):
    keep = mask != 255
    y = (mask == 1).float()
    p = logit.float().sigmoid()
    dice = 1 - (2 * (p * y).sum() + 1) / ((p * keep).sum() + y.sum() + 1)
    bce = F.binary_cross_entropy_with_logits(logit.float(), y, reduction="none")
    focal = torch.where(y.bool(), alpha, 1 - alpha) * (1 - (-bce).exp()) ** gamma * bce
    return 0.5 * dice + 0.5 * (focal * keep).sum() / keep.sum().clamp(min=1)


def augment(x, m):
    k = random.randrange(4)
    x, m = torch.rot90(x, k, (-2, -1)), torch.rot90(m, k, (-2, -1))
    if random.random() < 0.5:
        x, m = x.flip(-1), m.flip(-1)
    dy, dx = random.randint(-96, 96), random.randint(-96, 96)
    x, m = x.roll((dy, dx), (-2, -1)), m.roll((dy, dx), (-2, -1))
    if dy > 0:
        m[:, :dy] = 255
    if dy < 0:
        m[:, dy:] = 255
    if dx > 0:
        m[:, :, :dx] = 255
    if dx < 0:
        m[:, :, dx:] = 255
    return (
        (x - 0.5) * random.uniform(0.87, 1.13)
        + random.uniform(0.43, 0.57)
        + x * torch.randn_like(x) * 0.04
    ).clamp(0, 1), m


def splits(local=False):
    rows = json.loads((TRAIN / "public.json").read_text())
    if local:
        rows += json.loads((TRAIN / "local.json").read_text())
    groups = {}
    for r in rows:
        day = r["day"].replace("-", "")
        if groups.setdefault(day, r["split"]) != r["split"]:
            raise ValueError("Acquisition leakage")
    return rows


def train(out, config, resume=False, local=False, init=None):
    cfg = json.loads(config.read_text())
    out.mkdir(parents=True, exist_ok=True)
    seed = cfg["seed"]
    random.seed(seed)
    torch.manual_seed(seed)
    device = "cuda" if torch.cuda.is_available() else "cpu"
    print("training", device, flush=True)
    rows = splits(local)
    examples = {
        r["key"]: dict(np.load(TRAIN / (r["key"] + ".npz"))) for r in rows if r["split"] != "test"
    }
    learning = [r["key"] for r in rows if r["split"] == "train"]
    tune = [r["key"] for r in rows if r["split"] == "val"]
    if not tune:
        raise ValueError("Need validation data")
    sample = np.concatenate(
        [examples[k]["raw"][:, examples[k]["mask"] != 255][:, ::127] for k in learning], axis=1
    )
    limits = np.percentile(sample, cfg["percentiles"], axis=1).T.tolist()
    state = torch.load(out / "resume.pt", weights_only=True, map_location="cpu") if resume else None
    model = unet(not (resume or init))
    if init or resume:
        old = state if resume else torch.load(init, weights_only=True, map_location="cpu")
        model.load_state_dict(old["weights"])
        limits = old["limits"]
    model.to(device, memory_format=torch.channels_last)
    opt = torch.optim.AdamW(model.parameters(), lr=cfg["lr"] * (0.25 if local else 1))
    scaler = torch.amp.GradScaler("cuda", enabled=device == "cuda")
    history = []
    best = -1
    stale = 0
    if state:
        opt.load_state_dict(state["optimizer"])
        scaler.load_state_dict(state["scaler"])
        history, best, stale = state["history"], state["best"], state["stale"]
    for key, d in examples.items():
        d["x"] = torch.tensor(normalize(d.pop("raw").astype("float32"), d["mask"] != 255, limits))
        d["y"] = torch.tensor(d.pop("mask"))
    batch = cfg["batch"]

    def batches(keys):
        for i in range(0, len(keys), batch):
            x, y = (
                torch.stack([examples[k][j] for k in keys[i : i + batch]]).to(device)
                for j in ["x", "y"]
            )
            yield x, y

    for epoch in range(len(history), cfg["epochs"]):
        random.seed(seed + epoch)
        torch.manual_seed(seed + epoch)
        model.train()
        order = learning.copy()
        if local:
            extra = [k for k in learning if k.startswith("local/")]
            if not extra:
                raise ValueError("Missing local training examples")
            # Limit replay for the small pilot. Keep public validation positives
            # when the local validation date only has reviewed negatives.
            if "replay" in cfg:
                public = [k for k in learning if k.startswith("public/")]
                order = random.sample(public, min(cfg["replay"], len(public))) + extra
            else:
                order += random.choices(extra, k=len(learning) // 2)
        random.shuffle(order)
        total = 0.0
        for x, m in batches(order):
            opt.zero_grad(set_to_none=True)
            x, m = augment(x, m)
            with torch.autocast(device_type=device, enabled=device == "cuda"):
                logits = model(x.contiguous(memory_format=torch.channels_last))[:, 0]
                value = loss(logits, m, cfg["alpha"], cfg["gamma"])
            scaler.scale(value).backward()
            scaler.step(opt)
            scaler.update()
            total += value.item() * len(x)
        grid = torch.arange(0.15, 0.901, 0.05, device=device)
        counts = torch.zeros((3, len(grid)), device=device)
        model.eval()
        with torch.inference_mode():
            for x, m in batches(tune):
                prob = model(x.contiguous(memory_format=torch.channels_last))[:, 0].sigmoid()
                pred = (prob.unsqueeze(-1) > grid) & (m.unsqueeze(-1) != 255)
                counts[0] += (pred & (m.unsqueeze(-1) == 1)).sum((0, 1, 2))
                counts[1] += pred.sum((0, 1, 2))
                counts[2] += (m == 1).sum()
        dice = 2 * counts[0] / (counts[1] + counts[2]).clamp(min=1)
        metric = float(dice.max())
        threshold = round(float(grid[dice.argmax()]), 2)
        history.append(
            dict(epoch=epoch + 1, loss=total / len(order), val_dice=metric, threshold=threshold)
        )
        print(history[-1], flush=True)
        dump(out / "history.json", history)
        save = dict(weights=model.state_dict(), limits=limits, threshold=threshold)
        if metric > best:
            best, stale = metric, 0
            torch.save(
                dict(
                    save,
                    weights={
                        k: v.half() if v.is_floating_point() else v
                        for k, v in model.state_dict().items()
                    },
                ),
                out / "best.pt",
            )
        else:
            stale += 1
        torch.save(
            dict(
                save,
                history=history,
                best=best,
                stale=stale,
                optimizer=opt.state_dict(),
                scaler=scaler.state_dict(),
            ),
            out / "resume.tmp",
        )
        (out / "resume.tmp").replace(out / "resume.pt")
        if stale >= cfg["patience"]:
            break


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--out", type=Path, default=Path("data/training/run"))
    p.add_argument("--config", type=Path, default=Path("configs/experiment.json"))
    p.add_argument("--resume", action="store_true")
    p.add_argument("--local", action="store_true")
    p.add_argument("--init", type=Path)
    train(**vars(p.parse_args()))
