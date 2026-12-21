"""Import the Zenodo UEIKAP SAR subset and CVAT polygon labels."""

import csv
import io
import json
import os
import re
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

import numpy as np
from PIL import Image, ImageDraw

from .acquire import CACHE, dump
from .features import channels

TRAIN = Path(os.environ.get("WAKE_TRAIN", "data/training"))


def label_yolo(txt):
    mask = Image.new("L", (512, 512))
    draw = ImageDraw.Draw(mask)
    for row in txt.splitlines():
        if not row.strip():
            continue
        label, *points = row.split()
        if label == "1":  # UEIKAP YOLO polygons use 0 for hull, 1 for wake
            draw.polygon([float(v) * 512 for v in points], fill=1)
    return np.asarray(mask)


def ueikap(archive):
    out = TRAIN / "public"
    out.mkdir(parents=True, exist_ok=True)
    rows = []
    with zipfile.ZipFile(archive) as z:
        names = set(z.namelist())
        for idx, name in enumerate(
            sorted(n for n in names if "/images/" in n and n.endswith(".png"))
        ):
            txt = name.replace("/images/", "/labels/")[:-4] + ".txt"
            if txt not in names:
                raise ValueError(f"Missing annotation for {name}")
            day = re.search(r"2024[0-9]{4}", name).group()
            split = "test" if day == "20240313" else "val" if day == "20240401" else "train"
            # False-colour previews are contrast proxies, not calibrated backscatter.
            # B retains fine wake texture. Log stretch and standardize within the chip.
            rgb = np.asarray(Image.open(io.BytesIO(z.read(name))).convert("RGB"), dtype="float32")

            def proxy(plane, mu):
                q = np.log1p(plane)
                return mu + 2.5 * (q - q.mean()) / max(0.15, q.std())

            raw = channels(
                proxy(rgb[:, :, 2], -17), proxy(rgb[:, :, 1], -26), np.ones((512, 512), bool)
            )
            mask = label_yolo(z.read(txt).decode())
            ais = (
                name.rsplit("/images/", 1)[0]
                + "/AIS_interpolated_SAR_UEIKAP/"
                + Path(name).stem.replace("FalseColorVVVH", "VV")
                + ".tif.csv"
            )
            info = next(csv.DictReader(io.StringIO(z.read(ais).decode()))) if ais in names else {}
            key = f"public/{idx:04d}"
            np.savez(TRAIN / (key + ".npz"), raw=raw.astype("float16"), mask=mask)
            rows.append(
                dict(key=key, day=day, split=split, original=name, ais=info, orbit="unspecified")
            )
    dump(TRAIN / "public.json", rows)
    return rows


LABELS = {"turbulent_scar": 1, "kelvin_arm": 2, "vessel": 3, "uncertain": 255}


def cvat(xml, source, dest=TRAIN):
    """Only explicit reviewed frames become examples, including reviewed empty ocean."""
    result = []
    for item in ET.parse(xml).findall("image"):
        if item.find("tag[@label='reviewed']") is None:
            continue
        key = Path(item.attrib["name"]).stem
        data = np.load(source / (key + ".npz"))
        meta = json.loads((source / (key + ".json")).read_text())
        if (int(item.get("width")), int(item.get("height"))) != (512, 512):
            raise ValueError("Expected 512x512 CVAT source")
        component = Image.new("L", (512, 512))
        d = ImageDraw.Draw(component)
        for poly in sorted(item.findall("polygon"), key=lambda p: LABELS[p.get("label")]):
            d.polygon(
                [tuple(map(float, s.split(","))) for s in poly.get("points").split(";")],
                fill=LABELS[poly.get("label")],
            )
        for box in item.findall("box"):
            if box.get("label") != "vessel":
                raise ValueError("Use polygons for wake annotations")
            d.rectangle([float(box.get(i)) for i in ("xtl", "ytl", "xbr", "ybr")], fill=3)
        comp = np.array(component)
        mask = np.isin(comp, [1, 2]).astype("uint8")
        mask[(comp == 255) | ~data["valid"]] = 255
        (dest / "local").mkdir(parents=True, exist_ok=True)
        np.savez(dest / "local" / (key + ".npz"), raw=data["raw"], mask=mask, components=comp)
        result.append(
            dict(key="local/" + key, split=meta["split"], day=meta["utc"][:10], orbit=meta["orbit"])
        )
    dump(dest / "local.json", result)
    return result


if __name__ == "__main__":
    import argparse

    p = argparse.ArgumentParser()
    p.add_argument("--cvat", type=Path)
    p.add_argument("--source", type=Path, default=Path("data/processed"))
    p.add_argument("--zip", type=Path, default=CACHE / "UEIKAP_SAR.zip")
    a = p.parse_args()
    if a.cvat:
        cvat(a.cvat, a.source)
    else:
        ueikap(a.zip)
