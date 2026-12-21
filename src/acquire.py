"""Acquire historical radar data, the study polygon, and local AIS observations."""

import argparse
import json
import os
import sqlite3
import zipfile
from datetime import datetime, timezone
from pathlib import Path

import requests

CACHE = Path(os.environ.get("WAKE_CACHE", "data/raw"))
BUNDLE = Path("data/demo")
PC = "https://planetarycomputer.microsoft.com/api"
BOX = (-120.10, 33.92, -119.20, 34.32)
PILOT = [-119.48, 34.1033]
NOAA = "https://coast.noaa.gov/arcgis/rest/services/Hosted/NationalMarineSanctuaries/FeatureServer/0/query"


def dump(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, allow_nan=False, indent=2), encoding="utf8")


def get_json(url, **k):
    r = requests.get(url, params=k, timeout=45)
    r.raise_for_status()
    return r.json()


def catalog(year=2024):
    data = get_json(
        PC + "/stac/v1/search",
        collections="sentinel-1-rtc",
        limit=200,
        bbox="-119.482,34.1013,-119.478,34.1053",
        datetime=f"{year}-01-01T00:00:00Z/{year}-12-31T23:59:59Z",
    )
    if any(link["rel"] == "next" for link in data["links"]):
        raise ValueError("Narrow the year or paginate the catalog")
    scenes = []
    for item in data["features"]:
        p = item["properties"]
        if (
            p["sar:instrument_mode"] != "IW"
            or p["sar:pixel_spacing_range"] != 10
            or not {"vv", "vh"} <= item["assets"].keys()
        ):
            continue
        scenes.append(
            dict(
                scene=item["id"],
                utc=p["datetime"],
                start=p["start_datetime"],
                end=p["end_datetime"],
                orbit=p["sat:orbit_state"],
                relative_orbit=p["sat:relative_orbit"],
                epsg=p["proj:epsg"],
                source="Sentinel-1 RTC gamma0",
                incidence_deg=None,
                **{b: item["assets"][b]["href"] for b in ("vv", "vh")},
            )
        )
    dump(f"data/manifest-{year}.json", scenes)
    boundary = get_json(
        NOAA,
        where="sitename LIKE 'Channel Islands%'",
        outFields="sitename,unitname",
        outSR=4326,
        returnGeometry="true",
        geometryPrecision=6,
        f="geojson",
    )
    if not boundary.get("features"):
        raise ValueError("Missing sanctuary geometry")
    dump(BUNDLE / "sanctuary.geojson", boundary)
    return scenes


def download(url, path):
    if path.exists():
        return
    path.parent.mkdir(exist_ok=True, parents=True)
    tmp = path.with_suffix(path.suffix + ".part")
    with requests.get(url, stream=True, timeout=120) as r, tmp.open("wb") as out:
        r.raise_for_status()
        for chunk in r.iter_content(1024**2):
            out.write(chunk)
    tmp.replace(path)


def ais(day, scenes, source=None):
    """Keep only small UTC windows and remove names before publication."""
    import duckdb

    times = [
        round(datetime.fromisoformat(s["utc"].replace("Z", "+00:00")).timestamp())
        for s in scenes
        if s["utc"][:10] == day
    ]
    if not times:
        raise ValueError("No scene on " + day)
    if not source:
        source = CACHE / ("AIS_" + day.replace("-", "_") + ".zip")
        download(
            f"https://coast.noaa.gov/htdata/CMSP/AISDataHandler/{day[:4]}/{source.name}", source
        )
    db = duckdb.connect(config={"threads": 4, "memory_limit": "1GB"})
    if source.suffix == ".zip":
        # Decompress to a temporary file to avoid buffering a multi-GB CSV in Python.
        import shutil
        import tempfile

        with zipfile.ZipFile(source) as z, tempfile.TemporaryDirectory() as d:
            tmp = Path(d) / "ais.csv"
            with (
                z.open(next(n for n in z.namelist() if n.endswith(".csv"))) as f,
                tmp.open("wb") as out,
            ):
                shutil.copyfileobj(f, out, 1024 * 1024)
            return ais(day, scenes, tmp)
    db.read_csv(str(source), header=True, all_varchar=True).create_view("broadcasts")
    where = " OR ".join(f"abs(t - {t})<=600" for t in times)
    db.execute(f"""
        create temp table points as
        with p as (select MMSI as mmsi, cast(epoch(try_cast(BaseDateTime as timestamp)) as bigint) as t,
        try_cast(LON as double) as x, try_cast(LAT as double) as y, try_cast(SOG as double) as speed,
        try_cast(COG as double) as course, try_cast(Heading as int) as heading,
        VesselType as vessel_type, try_cast(Length as float) as length, try_cast(Width as float) as width
        from broadcasts)
        select * from p where y between 33.82 and 34.42 and x between -120.22 and -119.08
        and regexp_full_match(mmsi,'[0-9]{{9}}') and (speed is null or speed between 0 and 75)
        and ({where}) qualify count(distinct (x,y)) over(partition by mmsi,t)=1
        and row_number() over(partition by mmsi,t)=1
    """)
    local = Path("data/ais")
    local.mkdir(exist_ok=True, parents=True)
    db.execute(f"copy points to '{local / day}.parquet' (format parquet)")
    rows = db.execute("select * from points order by mmsi,t").fetchall()
    BUNDLE.mkdir(exist_ok=True, parents=True)
    with sqlite3.connect(BUNDLE / "ais.db") as con:
        con.execute("""CREATE TABLE IF NOT EXISTS points(mmsi text,t integer,x real,y real,
            speed real,course real,heading integer,vessel_type text,length real,width real,
            PRIMARY KEY(t,mmsi)) WITHOUT ROWID""")
        for t in times:
            con.execute("delete from points where t between ? and ?", (t - 600, t + 600))
        con.executemany("INSERT INTO points VALUES(?,?,?,?,?,?,?,?,?,?)", rows)
    print(day, len(rows), "observations", flush=True)


def rtc(scene, lon, lat, target, size=896):
    """Read only the COG windows required for one demo tile. Save dB as VV,VH."""
    import certifi
    import numpy as np
    import rasterio
    from pyproj import Transformer
    from rasterio.windows import Window

    arr = []
    with rasterio.Env(
        GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR",
        CURL_CA_BUNDLE=certifi.where(),
        GDAL_HTTP_TIMEOUT="40",
        GDAL_HTTP_MAX_RETRY="2",
    ):
        for band in ("vv", "vh"):
            signed = get_json(PC + "/sas/v1/sign", href=scene[band])["href"]
            with rasterio.open(signed) as src:
                if src.crs.to_epsg() != 32611 or src.res != (10, 10):
                    raise ValueError("Expected 10 m UTM zone 11N")
                x, y = Transformer.from_crs(4326, src.crs, always_xy=True).transform(lon, lat)
                r, c = src.index(x, y)
                w = Window(c - size // 2, r - size // 2, size, size)
                power = src.read(1, window=w, boundless=True, fill_value=-32768)
                arr.append(np.where(power > 0, 10 * np.log10(np.maximum(power, 1e-10)), -9999))
                tf = src.window_transform(w)
    target.parent.mkdir(parents=True, exist_ok=True)
    with rasterio.open(
        target,
        "w",
        driver="GTiff",
        height=size,
        width=size,
        count=2,
        dtype="float32",
        crs=32611,
        transform=tf,
        nodata=-9999,
        compress="deflate",
    ) as dst:
        dst.write(np.stack(arr))
        dst.descriptions = ("VV", "VH")
    dump(target.with_suffix(".json"), dict(scene, center=[lon, lat], transform=list(tf)[:6]))


def gee(project, year=2024, limit=10):
    """Export separate calibrated sigma0 scenes. Run ee.Authenticate() once first."""
    import ee

    ee.Initialize(project=project)
    region = ee.Geometry.Rectangle(BOX)
    images = (
        ee.ImageCollection("COPERNICUS/S1_GRD")
        .filterBounds(ee.Geometry.Point(PILOT))
        .filterDate(f"{year}-01-01", f"{year + 1}-01-01")
        .filter(ee.Filter.eq("instrumentMode", "IW"))
        .filter(ee.Filter.eq("resolution_meters", 10))
    )
    for pol in ("VV", "VH"):
        images = images.filter(ee.Filter.listContains("transmitterReceiverPolarisation", pol))
    ids = (
        images.sort("system:time_start", False)
        .limit(limit)
        .aggregate_array("system:index")
        .getInfo()
    )
    for name in ids:
        img = ee.Image("COPERNICUS/S1_GRD/" + name)
        meta = img.toDictionary(
            [
                "orbitProperties_pass",
                "relativeOrbitNumber_start",
                "system:time_start",
                "system:time_end",
            ]
        ).getInfo()
        meta["incidence_deg"] = (
            img.select("angle").reduceRegion(ee.Reducer.mean(), region, 1000).getInfo()["angle"]
        )
        meta["scene"] = name
        meta["source"] = "GEE sigma0"
        meta["orbit"] = meta["orbitProperties_pass"].lower()
        for k in ("start", "end"):
            meta[k] = datetime.fromtimestamp(
                meta["system:time_" + k] / 1000, timezone.utc
            ).isoformat()
        meta["utc"] = datetime.fromtimestamp(
            (meta["system:time_start"] + meta["system:time_end"]) / 2000, timezone.utc
        ).isoformat()
        dump(CACHE / (name + ".json"), meta)
        task = ee.batch.Export.image.toDrive(
            image=img.select(["VV", "VH"]).float().unmask(-9999),
            description=name,
            folder="WakeWatch",
            region=region,
            crs="EPSG:32611",
            crsTransform=[10, 0, 0, 0, -10, 0],
            maxPixels=1e9,
            fileFormat="GeoTIFF",
            formatOptions={"cloudOptimized": True, "noData": -9999},
        )
        task.start()
        print(name, task.id)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--year", type=int, default=2024)
    p.add_argument("--gee-project")
    p.add_argument("--days", nargs="*")
    args = p.parse_args()
    if args.gee_project:
        gee(args.gee_project, args.year)
    else:
        items = catalog(args.year)
        for day in args.days or []:
            ais(day, items)
