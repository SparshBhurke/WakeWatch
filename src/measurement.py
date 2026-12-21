"""Compare saved full-tile hypotheses with the pilot's visible scar polygons."""

import json
from pathlib import Path
from xml.etree import ElementTree as ET

import numpy as np
from affine import Affine
from pyproj import Transformer
from shapely.geometry import Polygon, shape
from shapely.ops import transform

from .acquire import BUNDLE, dump


def measure(xml=Path("data/annotations/pilot.xml")):
    tiles = {t["id"]: t for t in json.loads((BUNDLE / "tiles.json").read_text())}
    project = Transformer.from_crs(4326, 32611, always_xy=True).transform
    output = []
    for image in ET.parse(xml).findall("image"):
        if image.find("tag[@label='reviewed']") is None:
            continue
        key, row, col = Path(image.get("name")).stem.rsplit("_", 2)
        tf = Affine(*tiles[key]["transform"]) @ Affine.translation(int(col) + 0.5, int(row) + 0.5)
        fc = json.loads((BUNDLE / "saved" / (key + ".json")).read_text())
        for scar in image.findall("polygon[@label='turbulent_scar']"):
            xy = np.array(
                [tf @ tuple(map(float, s.split(","))) for s in scar.get("points").split(";")]
            )
            ref = Polygon(xy)
            # Use the longest side of the minimum rotated enclosing rectangle as the scar axis.
            edges = np.diff(np.asarray(ref.minimum_rotated_rectangle.exterior.coords), axis=0)
            lengths = np.linalg.norm(edges, axis=1)
            dx, dy = edges[lengths.argmax()]
            axis = np.degrees(np.arctan2(dx, dy)) % 180
            item = dict(
                tile=key,
                split=tiles[key]["split"],
                manual_span_m=round(float(lengths.max())),
                manual_axis_deg=round(float(axis), 1),
                overlap_fraction=0.0,
            )
            for f in fc["features"]:
                poly = transform(project, shape(f["geometry"]))
                fraction = poly.intersection(ref).area / ref.area
                if fraction <= item["overlap_fraction"]:
                    continue
                p = f["properties"]
                item.update(
                    overlap_fraction=fraction,
                    model_length_m=p["wake_length_m"],
                    model_axis_deg=p["axis_deg"],
                    axis_difference_deg=round(
                        float(abs((axis - p["axis_deg"] + 90) % 180 - 90)), 1
                    ),
                    length_difference_m=round(float(p["wake_length_m"] - lengths.max())),
                )
            output.append(item)
    return output


if __name__ == "__main__":
    dump("reports/measurement.json", measure())
