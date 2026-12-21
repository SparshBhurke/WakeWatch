"""Interpolate acquisition time and incidence angle at each tile centre from the GRD grid."""

import json
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from functools import lru_cache
from xml.etree import ElementTree

import numpy as np
from scipy.interpolate import LinearNDInterpolator

from .acquire import BUNDLE, CACHE, PC, download, dump, get_json


@lru_cache
def grid(vv):
    url = (
        vv.replace("sentinel1euwestrtc", "sentinel1euwest")
        .replace("sentinel1-grd-rtc", "s1-grd")
        .replace("measurement/iw-vv.rtc.tiff", "annotation/iw-vv.xml")
    )
    if url == vv:
        raise ValueError("Expected Planetary Computer RTC URL")
    path = CACHE / "grids" / (vv.split("/")[-3] + ".xml")
    if not path.exists():
        download(get_json(PC + "/sas/v1/sign", href=url)["href"], path)
    coords = []
    values = []
    for point in ElementTree.parse(path).iter("geolocationGridPoint"):
        coords.append([float(point.findtext(k)) for k in ("longitude", "latitude")])
        t = datetime.fromisoformat(point.findtext("azimuthTime")).replace(tzinfo=timezone.utc)
        values.append([t.timestamp(), float(point.findtext("incidenceAngle"))])
    if not coords:
        raise ValueError("Missing source geolocation grid")
    return LinearNDInterpolator(coords, values)


def refine(tile):
    t, angle = grid(tile["vv"])(tile["center"])[0]
    if not np.isfinite([t, angle]).all():
        return
    tile.setdefault("midpoint_utc", tile["utc"])
    tile.update(
        utc=datetime.fromtimestamp(t, timezone.utc).isoformat().replace("+00:00", "Z"),
        incidence_deg=round(angle, 2),
    )


if __name__ == "__main__":
    tiles = json.loads((BUNDLE / "tiles.json").read_text())
    with ThreadPoolExecutor(3) as pool:
        list(pool.map(grid, sorted({t["vv"] for t in tiles})))
    for t in tiles:
        refine(t)
        print(t["id"], t["utc"], t["incidence_deg"])
    dump(BUNDLE / "tiles.json", tiles)
