"""Stage only explicit Space assets. Optional --publish updates the requested Space."""

import argparse
import hashlib
import json
import shutil
from pathlib import Path

from .acquire import BUNDLE, CACHE, dump


def package(weights, stage, publish=False, snapshots=False):
    stage.mkdir(parents=True, exist_ok=True)
    (stage / "src").mkdir(exist_ok=True)
    for p in ["README.md", "app.py", "requirements.txt", "shoreline.json", "GSHHG-LICENSE.txt"]:
        shutil.copyfile(Path("deployment/huggingface") / p, stage / p)
    for module in ["__init__", "features", "model", "physics", "inference", "upload_radar"]:
        shutil.copyfile(Path("src") / (module + ".py"), stage / "src" / (module + ".py"))
    for p in ["sanctuary.geojson", "tiles.json"]:
        shutil.copyfile(BUNDLE / p, stage / p)
    (stage / "tiles").mkdir(exist_ok=True)
    ids = [t["id"] for t in json.loads((stage / "tiles.json").read_text())]
    for key in ids:
        shutil.copyfile(
            Path("data/processed/tiles") / (key + ".npz"), stage / "tiles" / (key + ".npz")
        )
    shutil.copyfile(weights, stage / "model.pt")
    shutil.copyfile(weights.with_name("mumbai-vv.pt"), stage / "mumbai-vv.pt")
    digest = hashlib.sha256((stage / "model.pt").read_bytes()).hexdigest()
    print("model SHA256", digest, flush=True)
    if snapshots:
        import torch

        from .inference import Engine

        torch.set_num_threads(5)
        e = Engine(stage, stage / "model.pt", "cpu")
        for key in ids:
            result = e.predict(key)
            result["weights_sha256"] = digest
            dump(BUNDLE / "saved" / (key + ".json"), result)
            print(key, len(result["features"]), flush=True)
    if publish:
        from huggingface_hub import HfApi

        space = "SparshBhurke/wakewatch"
        print(
            HfApi().upload_folder(
                repo_id=space,
                repo_type="space",
                folder_path=stage,
                allow_patterns=[
                    "src/*.py",
                    "app.py",
                    "README.md",
                    "requirements.txt",
                    "model.pt",
                    "mumbai-vv.pt",
                    "tiles.json",
                    "sanctuary.geojson",
                    "shoreline.json",
                    "GSHHG-LICENSE.txt",
                ]
                + ["tiles/" + k + ".npz" for k in ids],
                commit_message="Publish WakeWatch inference and catalog " + digest[:10],
            )
        )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("weights", type=Path)
    p.add_argument("--stage", type=Path, default=CACHE / "space")
    p.add_argument("--publish", action="store_true")
    p.add_argument("--snapshots", action="store_true")
    package(**vars(p.parse_args()))
