"""Small, ephemeral upload requests. Render never opens TIFFs or forwards AIS to the Space."""

import base64
import math
from collections import defaultdict
from datetime import datetime, timezone
from typing import Annotated, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    FiniteFloat,
    StringConstraints,
    model_validator,
)

from src.matching import attach_matches, interpolate_tracks

MAX_BODY = 9 * 1024**2
MMSI = Annotated[str, StringConstraints(pattern=r"^[0-9]{9}$")]
# Fields are MMSI, UTC seconds, longitude, latitude, speed, course, length.
Report = tuple[
    MMSI,
    FiniteFloat,
    FiniteFloat,
    FiniteFloat,
    FiniteFloat | None,
    FiniteFloat | None,
    FiniteFloat | None,
]


class Radar(BaseModel):
    model_config = ConfigDict(extra="forbid")
    width: int = Field(ge=128, le=1024)
    height: int = Field(ge=128, le=1024)
    epsg: int
    bounds: tuple[FiniteFloat, FiniteFloat, FiniteFloat, FiniteFloat]
    pixels: str = Field(max_length=5592408)
    orbit: Literal["ascending", "descending", "unknown"]
    product: Literal["auto", "rtc", "copernicus", "gee"] = "auto"

    @model_validator(mode="after")
    def check_grid(self):
        w, s, e, n = self.bounds
        if not (
            self.epsg in (4326, 3857) or 32601 <= self.epsg <= 32660 or 32701 <= self.epsg <= 32760
        ):
            raise ValueError("Unsupported EPSG code")
        if not (-3e7 < w < e < 3e7 and -3e7 < s < n < 3e7):
            raise ValueError("Invalid extent")
        if (
            len(self.pixels) != 4 * ((4 * self.width * self.height + 2) // 3)
            or len(base64.b64decode(self.pixels, validate=True)) != 4 * self.width * self.height
        ):
            raise ValueError("Invalid sample count")
        return self


class Upload(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    utc: datetime
    radar: Radar | None = None
    catalog_id: str | None = Field(default=None, max_length=45)
    reports: list[Report] = Field(default_factory=list, max_length=20000)

    @model_validator(mode="after")
    def check_form(self):
        if bool(self.radar) == bool(self.catalog_id) or (not self.radar and not self.reports):
            raise ValueError("Choose one source and supply AIS for catalog mode")
        if self.utc.tzinfo is None or not 2014 <= self.utc.year <= 2100:
            raise ValueError("Supply acquisition time with a UTC offset")
        return self


def prepare_tracks(upload, utc):
    t = datetime.fromisoformat(utc.replace("Z", "+00:00")).timestamp()
    grouped = defaultdict(dict)
    for m, ts, x, y, speed, course, length in upload.reports:
        if m == "000000000" or abs(ts - t) > 300 or not (-180 <= x <= 180 and -90 <= y <= 90):
            continue
        p = dict(
            mmsi=m,
            t=ts,
            x=x,
            y=y,
            vessel_type=None,
            speed=speed if speed is not None and 0 <= speed <= 80 else None,
            course=course if course is not None and 0 <= course < 360 else None,
            length=length if length is not None and 0 < length <= 500 else None,
        )
        # Discard conflicting duplicate fixes instead of choosing an arbitrary one.
        prev = grouped[m].get(ts, p)
        grouped[m][ts] = p if prev and (prev["x"], prev["y"]) == (x, y) else None
    ordered = {
        m: [r for ts, r in sorted(rows.items()) if r is not None] for m, rows in grouped.items()
    }
    return interpolate_tracks(ordered, t)


def parse_request(body, tiles):
    upload = Upload.model_validate_json(body)
    if upload.radar:
        tile = dict(
            id="upload",
            utc=upload.utc.astimezone(timezone.utc).isoformat(),
            scene="Sentinel-1 user window",
        )
        payload = upload.radar.model_dump_json(exclude_defaults=True)
    else:
        tile = tiles[upload.catalog_id].copy()
        payload = None
    tracks = prepare_tracks(upload, tile["utc"])
    if upload.reports and not tracks:
        raise ValueError("no interpolation")
    return tile, payload, tracks, len(upload.reports)


def check_output(data, tile):
    box = data.get("bounds")
    if (
        not isinstance(box, list)
        or len(box) != 4
        or not all(isinstance(v, (int, float)) and math.isfinite(v) for v in box)
    ):
        raise ValueError("Invalid bounds")
    w, s, e, n = box
    if not (-180 <= w < e <= 180 and -81 < s < n < 85 and e - w < 1 and n - s < 0.3):
        raise ValueError("Invalid footprint")
    if "quality" in data:
        q = data["quality"]
        counts = (
            "pixels",
            "grid_pixels",
            "analyzed_pixels",
            "vv_pixels",
            "vh_pixels",
            "paired_pixels",
            "vh_filled_pixels",
            "above_threshold",
            "components",
        )
        if not isinstance(q, dict) or not all(
            type(q.get(k)) is int and 0 <= q[k] <= 1536**2 for k in counts
        ):
            raise ValueError("Invalid radar quality")
        low = q.get("vh_below_floor_fraction")
        if not (
            0 < q["analyzed_pixels"] <= q["grid_pixels"]
            and q["above_threshold"] <= q["analyzed_pixels"]
            and 0 < q["vv_pixels"] <= q["pixels"] <= 1024**2
            and q["paired_pixels"] <= min(q["vv_pixels"], q["vh_pixels"])
            and q["vh_pixels"] <= q["pixels"]
            and q.get("reason") in ("missing_vh", "sparse_vh", "weak_vh", "dual")
            and all(
                type(v) in (int, float) and 0 <= v <= 1
                for v in (data.get("threshold"), q.get("peak_score"), 0 if low is None else low)
            )
        ):
            raise ValueError("Inconsistent radar quality")
    for key, limit in (("preview", 750000), ("heatmap", 500000)):
        if key == "heatmap" and key not in data:
            continue
        image = data.get(key)
        if not isinstance(image, str) or len(image) > limit:
            raise ValueError("Invalid preview")
        decoded = base64.b64decode(image, validate=True)
        if decoded[:4] != b"RIFF" or decoded[8:12] != b"WEBP":
            raise ValueError("Invalid preview")
    tile["bounds"] = box
    return data


def match_upload(fc, tile, tracks, records):
    w, s, e, n = tile["bounds"]
    # Include edge candidates and nearby ships for continuity. No catalog AIS/history.
    local = [
        tr
        for tr in tracks
        if w - 0.12 < tr["pos"][0] < e + 0.12 and s - 0.12 < tr["pos"][1] < n + 0.12
    ]
    if len(local) > 1500:
        raise ValueError("Too many tracks")
    attach_matches(fc, tile, local, [])
    fc["upload"] = {
        "reports": records,
        "interpolated": len(tracks),
        "in_view": len(fc["ais"]),
        "source": "user CSV" if records else "no AIS",
    }
    return fc
