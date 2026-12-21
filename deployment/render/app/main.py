"""One lightweight API worker. Only the Space imports PyTorch or raster libraries."""

import asyncio
import json
import math
import os
import secrets
from collections import OrderedDict, deque
from pathlib import Path
from time import monotonic

import httpx
from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field

from src.matching import ROOT, run_match

from .uploads import MAX_BODY, check_output, match_upload, parse_request

STATIC = Path(__file__).resolve().parents[1] / "static"
TILES = {x["id"]: x for x in json.loads((ROOT / "tiles.json").read_text())}
HF = os.environ.get("SPACE_URL", "https://sparshbhurke-wakewatch.hf.space").rstrip("/")
SAVED = ROOT / "saved"
SAVED_COUNTS = {
    key: len(json.loads((SAVED / f"{key}.json").read_text())["features"])
    for key in TILES
    if (SAVED / f"{key}.json").is_file()
}
app = FastAPI(title="WakeWatch", version="1.0")
if os.getenv("LOCAL_DEV") == "1":
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
        allow_methods=["GET", "POST"],
        allow_headers=["Content-Type"],
    )
app.mount("/static", StaticFiles(directory=STATIC), name="static")
app.mount("/preview", StaticFiles(directory=ROOT / "preview"), name="previews")
jobs = OrderedDict()
tasks = set()
submissions = deque()
upload_lock = asyncio.Lock()
MAX_SECONDS = 180


class Inference(BaseModel):
    model_config = ConfigDict(extra="forbid")
    tile_id: str = Field(max_length=45, pattern=r"^[a-zA-Z0-9_-]+$")


def check(tile_id):
    if tile_id not in TILES:
        raise HTTPException(404, "Unknown tile")
    return TILES[tile_id]


@app.get("/")
def project():
    return FileResponse(STATIC / "project.html")


@app.get("/dashboard")
def index():
    return FileResponse(STATIC / "index.html")


@app.get("/demo.mp4")
def walkthrough():
    return FileResponse(ROOT.parents[1] / "reports" / "WakeWatch.mp4", media_type="video/mp4")


@app.get("/health")
def health():
    return {"ok": True, "tiles": len(TILES), "mode": "remote"}


@app.get("/api/tiles")
def tiles():
    return [
        {
            **{
                k: t.get(k)
                for k in (
                    "id",
                    "utc",
                    "bounds",
                    "center",
                    "orbit",
                    "relative_orbit",
                    "scene",
                    "source",
                    "depth_m",
                    "incidence_deg",
                    "split",
                    "shape",
                )
            },
            "preview": f"/preview/{key}.webp",
            "saved": key in SAVED_COUNTS,
            "saved_count": SAVED_COUNTS.get(key),
        }
        for key, t in TILES.items()
    ]


@app.get("/api/sanctuary")
def sanctuary():
    return FileResponse(ROOT / "sanctuary.geojson", media_type="application/geo+json")


@app.get("/api/tiles/{tile_id}/ais")
def ais(tile_id: str):
    t = check(tile_id)
    return run_match({"features": []}, t)


@app.get("/api/tiles/{tile_id}/saved")
def saved(tile_id: str):
    t = check(tile_id)
    path = SAVED / (tile_id + ".json")
    if not path.is_file():
        raise HTTPException(404, "No saved run for this tile")
    data = json.loads(path.read_text())
    data["mode"] = "saved"
    return run_match(data, t)


def validate(data, tile):
    if (
        data.get("type") != "FeatureCollection"
        or data.get("tile_id") != tile["id"]
        or len(data["features"]) > 40
    ):
        raise ValueError("Unexpected result")
    w, s, e, n = tile["bounds"]

    def point(pt):
        x, y = pt
        if not w - 0.0003 <= x <= e + 0.0003 or not s - 0.0003 <= y <= n + 0.0003:
            raise ValueError("Coordinates outside tile")

    for f in data["features"]:
        g = f["geometry"]
        p = f["properties"]
        if f.get("type") != "Feature" or g["type"] not in ("Polygon", "MultiPolygon"):
            raise ValueError("Expected polygon")
        polys = g["coordinates"] if g["type"] == "MultiPolygon" else [g["coordinates"]]
        if not polys:
            raise ValueError("Empty geometry")
        for poly in polys:
            if not poly:
                raise ValueError("Missing rings")
            for ring in poly:
                if len(ring) < 4 or ring[0] != ring[-1]:
                    raise ValueError("Invalid ring")
                for xy in ring:
                    point(xy)
        point(p["origin"])
        if not 0 <= p["wake_confidence"] <= 1 or not 0 < p["wake_length_m"] < 30000:
            raise ValueError("Invalid measurements")
        for k in ("heading_deg", "speed_estimate_kn", "size_confidence", "arm_angle_deg"):
            if p.get(k) is not None and not math.isfinite(p[k]):
                raise ValueError("Non-finite value")
        if not all(
            isinstance(p[k], bool)
            for k in ("origin_reliable", "inside_sanctuary", "boundary_uncertain")
        ):
            raise ValueError("Invalid flags")
    return data


class SpaceError(Exception):
    pass


def space_failure(detail):
    if "quota" in detail.lower() or "429" in detail:
        raise SpaceError("GPU quota reached. Try later or open the saved run.")
    raise SpaceError("The inference service is unavailable. Retry or open a saved run.")


async def predict(tile, job, payload=None):
    headers = {}
    if token := os.environ.get("HF_TOKEN"):
        headers["Authorization"] = "Bearer " + token
    url = HF + "/gradio_api/call/" + ("analyze_window" if payload else "predict")
    timeout = httpx.Timeout(connect=12, read=160, write=12, pool=10)
    async with httpx.AsyncClient(timeout=timeout, headers=headers) as client:
        # The submit request is never replayed after an uncertain response.
        r = await client.post(url, json={"data": [payload or tile["id"]]})
        if not r.is_success:
            space_failure(str(r.status_code) + r.text[:512])
        event = r.json()["event_id"]
        if not event.isalnum():
            raise ValueError("Invalid event")
        job["stage"] = "queued"
        async with client.stream("GET", url + "/" + event) as response:
            if not response.is_success:
                space_failure(str(response.status_code))
            event_type = ""
            size = 0
            async for line in response.aiter_lines():
                size += len(line)
                if size > 1_800_000:
                    raise ValueError("Response too large")
                if line.startswith("event:"):
                    event_type = line[6:].strip()
                if not line.startswith("data:"):
                    continue
                if event_type == "error":
                    space_failure(line)
                if event_type == "generating":
                    job["stage"] = "analyzing"
                if event_type == "complete":
                    result = json.loads(line[5:])[0]
                    if payload:
                        if "error" in result:
                            raise SpaceError(
                                "Check radar projection, 5–20 m spacing and valid water pixels. Use a window under 15 km."
                            )
                        check_output(result, tile)
                    return validate(result, tile)
    raise SpaceError("The Space closed the connection before returning a prediction.")


async def worker(tile, job, upload=None):
    try:
        if upload is not None and upload[0] is None:
            # A CSV-only run reuses the segmentation, never the archive's AIS tracks.
            result = json.loads((SAVED / (tile["id"] + ".json")).read_text())
            result["mode"] = "saved"
        else:
            request = predict(tile, job) if upload is None else predict(tile, job, upload[0])
            result = await asyncio.wait_for(request, timeout=MAX_SECONDS)
            result["mode"] = "live"
        job["stage"] = "matching"
        if upload is None:
            result = await asyncio.to_thread(run_match, result, tile)
        else:
            result = await asyncio.to_thread(match_upload, result, tile, upload[1], upload[2])
        job.update(stage="completed", result=result)
    except (asyncio.TimeoutError, httpx.TimeoutException):
        job.update(stage="failed", error="Inference timed out. Please retry.")
    except SpaceError as exc:
        job.update(stage="failed", error=str(exc))
    except Exception as exc:
        print("Inference failed", type(exc).__name__, flush=True)
        job.update(stage="failed", error="No valid result returned. Check the scene and retry.")
    finally:
        if upload is not None:
            asyncio.get_running_loop().call_later(300, job.clear)


@app.post("/api/infer", status_code=202)
async def submit(req: Inference):
    return enqueue(check(req.tile_id))


@app.post("/api/uploads", status_code=202)
async def upload_scene(request: Request):
    if request.headers.get("content-type", "").split(";")[0] != "application/json":
        raise HTTPException(415, "Use the dashboard upload form.")
    if upload_lock.locked():
        raise HTTPException(429, "Another upload is being read. Retry shortly.")
    async with upload_lock:
        body = bytearray()
        async for part in request.stream():
            if len(body) + len(part) > MAX_BODY:
                raise HTTPException(413, "Use a smaller radar window or a regional AIS subset.")
            body.extend(part)
        try:
            tile, payload, tracks, records = await asyncio.to_thread(parse_request, body, TILES)
        except (ValueError, KeyError, OverflowError) as exc:
            if exc.args == ("no interpolation",):
                raise HTTPException(
                    422,
                    "No usable AIS positions at acquisition. Include fixes before and after the UTC time with a gap of at most five minutes.",
                ) from None
            raise HTTPException(
                422, "Invalid grid, UTC time or AIS records. Check the upload fields."
            ) from None
        return enqueue(tile, (payload, tracks, records))


def enqueue(tile, upload=None):
    now = monotonic()
    while submissions and now - submissions[0] > 60:
        submissions.popleft()
    for key in list(jobs):
        job = jobs[key]
        if not job or now - job["created"] > 900:
            jobs.pop(key)
        elif job["stage"] not in ("failed", "completed"):
            if upload is None and not job.get("private") and job["tile_id"] == tile["id"]:
                return {"job_id": key}
            raise HTTPException(429, "One inference is already running. Retry shortly.")
    if len(submissions) >= 5:
        raise HTTPException(429, "Demo rate limit reached. Retry in one minute.")
    submissions.append(now)
    if len(jobs) >= 20:
        jobs.popitem(last=False)
    key = secrets.token_urlsafe(18)
    jobs[key] = {
        "stage": "connecting",
        "tile_id": tile["id"],
        "created": now,
        "private": upload is not None,
    }
    task = asyncio.create_task(worker(tile, jobs[key], upload))
    tasks.add(task)
    task.add_done_callback(tasks.discard)
    return {"job_id": key}


@app.get("/api/jobs/{key}")
async def result(key: str):
    job = jobs.get(key)
    if not job or monotonic() - job["created"] > 900:
        raise HTTPException(404, "Run expired or service restarted. Retry.")
    response = {k: v for k, v in job.items() if k not in ("created", "private")}
    if job.get("private"):
        return JSONResponse(response, headers={"Cache-Control": "no-store"})
    return response
