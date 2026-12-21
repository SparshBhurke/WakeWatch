"""Exploratory upper bound using UEIKAP human annotations, never deployed automatically."""

import json
import math
import zipfile
from pathlib import Path

import numpy as np
import rasterio
from shapely.geometry import Polygon

from .acquire import CACHE, dump
from .dataset import TRAIN
from .physics import size_training


def experiment():
    samples = []
    with zipfile.ZipFile(CACHE / "UEIKAP_SAR.zip") as z:
        files = set(z.namelist())
        for row in json.loads((TRAIN / "public.json").read_text()):
            img = row["original"]
            ais = row["ais"]
            name = img.replace("/images/", "/images_tifs/")[:-4] + ".tif"
            if name not in files or not ais.get("Length"):
                continue
            mmsi = ais["MMSI"].split("_")[0]
            length = float(ais["Length"])
            if not 0 < length < 510 or mmsi != Path(img).stem.split("_")[-1]:
                continue
            if (
                not ais.get("A")
                or not ais.get("B")
                or abs(float(ais["A"]) + float(ais["B"]) - length) > 2
            ):
                continue
            txt = img.replace("/images/", "/labels/")[:-4] + ".txt"
            lines = [line.split() for line in z.read(txt).decode().splitlines() if line.strip()]
            if sorted(line[0] for line in lines) != ["0", "1"]:
                continue
            with rasterio.MemoryFile(z.read(name)) as mem, mem.open() as ds:
                if ds.crs.to_epsg() != 4326:
                    continue
                x, y = float(ais["Longitude"]), float(ais["Latitude"])
                if (
                    not ds.bounds.left < x < ds.bounds.right
                    or not ds.bounds.bottom < y < ds.bounds.top
                ):
                    continue
                scale = np.array([111320 * math.cos(math.radians(y)), 110950])
                # Data are latitude-longitude rasters. Use the actual geographic extent.
                step = scale * np.array([ds.width * ds.res[0], ds.height * ds.res[1]])
                local = (np.array([x - ds.bounds.left, ds.bounds.top - y])) * scale
            shapes = {int(t[0]): np.array(t[1:], float).reshape(-1, 2) * step for t in lines}
            hull, wake = shapes[0], shapes[1]
            if np.linalg.norm(hull.mean(axis=0) - local) > 1100:
                continue
            if min(np.linalg.norm(wake - local, axis=1)) > 950:
                continue

            def span(xy):
                return float(np.sqrt(np.sum((xy[:, None] - xy[None, :]) ** 2, axis=2)).max())

            ls = span(wake)
            if ls < 100:
                continue
            samples.append(
                dict(
                    verified=True,
                    mmsi=mmsi,
                    length=length,
                    wake_length_m=ls,
                    width_m=Polygon(wake).area / ls,
                    hull_extent_m=span(hull),
                )
            )
    report = size_training(samples, TRAIN / "public_size.joblib")
    report.update(
        distinct_mmsi=len(set(p["mmsi"] for p in samples)),
        features=["wake_length_m", "width_m"],
        extra_feature="hull_extent_m",
        deployed=False,
        scope="UEIKAP annotated geometry only",
    )
    dump(Path("reports/size.json"), report)
    print(report)


if __name__ == "__main__":
    experiment()
