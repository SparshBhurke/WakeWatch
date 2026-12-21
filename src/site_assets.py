"""Plot the reviewed VV arrays and model masks used in the public results viewer."""

import json
from pathlib import Path

import numpy as np
import rasterio
from PIL import Image
from scipy.ndimage import gaussian_filter

from .adapt import OUT
from .channel import DATA


def build():
    target = Path("deployment/render/static/examples")
    target.mkdir(parents=True, exist_ok=True)
    results = json.loads(Path("reports/channel-v2/review.json").read_text())
    for key in ("20230606T14_0", "20241010T01_0", "20230606T14_1"):
        record = next(r for r in results["chips"] if r["id"] == key)
        with np.load(DATA / "local" / (key + ".npz")) as a:
            vv = a["raw"][0].astype("float32")
            ref = a["mask"] == 1
        with rasterio.open(OUT / "masks" / (key + ".tif")) as ds:
            pred = ds.read(1) == 1
        assert (int(ref.sum()), int(pred.sum()), int((pred & ref).sum())) == (
            record["labeled"],
            record["predicted"],
            record["tp"],
        )
        fine = gaussian_filter(np.clip(vv, -50, 10), 1.6)
        anomaly = fine - 0.72 * gaussian_filter(fine, 30)
        lo, hi = np.percentile(anomaly, [1, 99])
        value = ((anomaly - lo) / max(hi - lo, 0.01)).clip(0, 1)
        rgb = np.stack((9 + 148 * value, 26 + 174 * value, 39 + 174 * value), axis=-1).astype(
            "uint8"
        )
        Image.fromarray(rgb).save(target / f"{key}.webp", quality=90)
        overlay = np.zeros((512, 512, 4), dtype="uint8")
        overlay[ref] = (255, 185, 89, 230)
        overlay[pred] = (69, 240, 230, 230)
        overlay[pred & ref] = (255, 255, 255, 255)
        Image.fromarray(overlay).save(target / f"{key}.png")


if __name__ == "__main__":
    build()
