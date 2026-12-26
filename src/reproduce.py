"""Download trusted artifacts or re-fetch the source tile windows outside the web service."""

import argparse
import hashlib
import json
from pathlib import Path

from .acquire import BUNDLE, CACHE, download, rtc

REVISION = "51c10cb65dabca0e667648dcb060651caa20a273"
BASE = f"https://huggingface.co/spaces/SparshBhurke/wakewatch/resolve/{REVISION}"
WEIGHTS = "6ba8cf936b1e30c045c8a981ea06a8aa8088d34926f71950d43380c08345fcd2"
VV_REVISION = "557593cf46a0b77ba213374a0cded2223c0d9753"
VV_WEIGHTS = "f0e3d6089b417c39227e222def88bd107da93ebbd9984a70b3616f93743933f7"


def verified(url, path, checksum, algorithm="sha256"):
    download(url, path)
    digest = hashlib.new(algorithm)
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024**2), b""):
            digest.update(block)
    if digest.hexdigest() != checksum:
        raise ValueError(f"Invalid file checksum for {path}")
    return path


def weights():
    return verified(BASE + "/model.pt", Path("data/training/release.pt"), WEIGHTS)


def vv_weights():
    url = f"https://huggingface.co/spaces/SparshBhurke/wakewatch/resolve/{VV_REVISION}/mumbai-vv.pt"
    return verified(url, Path("data/training/mumbai-vv.pt"), VV_WEIGHTS)


def public():
    path = CACHE / "UEIKAP_SAR.zip"
    return verified(
        "https://zenodo.org/records/18391027/files/UEIKAP_SAR.zip",
        path,
        "356148359a9ae6b7ae3d3cec2fb61304",
        "md5",
    )


def predict(key, device="cpu"):
    import torch

    from .inference import Engine
    from .matching import run_match

    torch.set_num_threads(4)
    tiles = {t["id"]: t for t in json.loads((BUNDLE / "tiles.json").read_text())}
    if key not in tiles:
        raise ValueError("Choose an ID in data/demo/tiles.json")
    root = CACHE / "replay"
    for name in ["tiles.json", "sanctuary.geojson", "tiles/" + key + ".npz"]:
        download(BASE + "/" + name, root / name)
    return run_match(Engine(root, weights(), device).predict(key), tiles[key])


def windows():
    for t in json.loads((BUNDLE / "tiles.json").read_text()):
        out = CACHE / "rtc" / (t["id"] + ".tif")
        if not (out.exists() and out.with_suffix(".json").exists()):
            rtc(t, *t["center"], out, size=t["shape"][0])


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("task", choices=["predict", "weights", "vv", "public", "windows"])
    p.add_argument("--tile", default="20240811T14_0")
    args = p.parse_args()
    if args.task == "predict":
        print(json.dumps(predict(args.tile)))
    elif args.task == "weights":
        print(weights())
    elif args.task == "vv":
        print(vv_weights())
    elif args.task == "public":
        print(public())
    else:
        windows()
