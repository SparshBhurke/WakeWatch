"""Custom radar and AIS regressions. No hosted calls or file credentials."""

import asyncio
import base64
import json
import time
from datetime import datetime

import httpx
import numpy as np
import pytest
from fastapi.testclient import TestClient

from deployment.render.app import main
from deployment.render.app.uploads import parse_request
from src.upload_radar import preview, read_window

TILE = main.TILES["20240811T14_0"]
T = datetime.fromisoformat(TILE["utc"].replace("Z", "+00:00")).timestamp()
ORIGIN = [-119.886534, 34.182147]
FIX = ["012345678", T, *ORIGIN, 16, 132, 366]


def radar():
    data = np.zeros((2, 128, 128), dtype="<i2")
    data[0] = -1400
    data[1] = -2100
    data[:, 0, :] = -10000
    return dict(
        width=128,
        height=128,
        bounds=[229520, 3789520, 230800, 3790800],
        epsg=32611,
        pixels=base64.b64encode(data).decode(),
        orbit="descending",
    )


def test_window_reprojection_and_nodata():
    root = main.STATIC.parents[1] / "huggingface"
    window = radar()
    db, valid, grid = read_window(window, root)
    assert not valid[0].any() and valid[1:].all()
    np.testing.assert_allclose(db[:, 50, 50], [-14, -21])
    assert grid["coast_mask"]
    bounds, img = preview(db, valid, grid)
    assert base64.b64decode(img)[8:12] == b"WEBP"
    assert -120 < bounds[0] < bounds[2] < -119 and 34 < bounds[1] < bounds[3] < 35
    window.update(epsg=4326, bounds=[150, -34, 150.014, -33.988])
    _, mask, grid = read_window(window, root)
    assert grid["epsg"] == 32756 and not grid["coast_mask"] and mask.any()
    window["bounds"] = [150, -34, 150.5, -33.85]
    with pytest.raises(ValueError):
        read_window(window, root)


def test_csv_cleaning_and_utc():
    reports = [FIX, FIX, ["123456789", T + 301, *ORIGIN, 9, 130, 100]]
    data = dict(catalog_id=TILE["id"], utc=TILE["utc"], reports=reports)
    _, _, tracks, _ = parse_request(json.dumps(data), main.TILES)
    assert len(tracks) == 1 and tracks[0]["mmsi"] == "012345678"
    reports.append([FIX[0], T, -120, 34, 16, 132, 366])
    with pytest.raises(ValueError, match="no interpolation"):
        parse_request(json.dumps(data), main.TILES)


@pytest.fixture
def api():
    main.jobs.clear()
    main.submissions.clear()
    with TestClient(main.app) as client:
        yield client


def completed(client, body):
    post = client.post("/api/uploads", json=body)
    assert post.status_code == 202
    for _ in range(100):
        res = client.get("/api/jobs/" + post.json()["job_id"])
        assert res.headers["cache-control"] == "no-store"
        job = res.json()
        assert job["stage"] != "failed", job
        if job["stage"] == "completed":
            return job["result"]
        time.sleep(0.01)
    pytest.fail("Upload did not finish")


def test_private_matching_never_uses_demo_tracks(api):
    body = {"catalog_id": TILE["id"], "utc": TILE["utc"], "reports": [FIX]}
    result = completed(api, body)
    assert result["mode"] == "saved"
    assert result["features"][0]["properties"]["ais_match"]["mmsi"] == FIX[0]
    assert result["features"][0]["properties"]["history_days"] == 0
    assert len(result["ais"]) == 1
    before = api.get("/api/tiles/" + TILE["id"] + "/saved").json()
    assert before["ais"][0]["mmsi"] != FIX[0]


def test_upload_dispatch_isolated_from_catalog(api, monkeypatch):
    async def infer(tile, job, payload):
        assert tile["id"] == "upload" and json.loads(payload) == radar()
        assert FIX[0] not in payload
        tile["bounds"] = TILE["bounds"]
        result = json.loads((main.SAVED / (TILE["id"] + ".json")).read_text())
        result["tile_id"] = "upload"
        return result

    monkeypatch.setattr(main, "predict", infer)
    body = dict(utc=TILE["utc"], radar=radar(), reports=[FIX])
    result = completed(api, body)
    assert result["mode"] == "live" and result["upload"]["reports"] == 1
    assert result["features"][0]["properties"]["classification"] == "matched"
    body["reports"] = []
    blank = completed(api, body)
    assert blank["ais"] == []
    assert blank["features"][0]["properties"]["classification"] == "insufficient_data"
    assert not any("pixels" in str(job) for job in main.jobs.values())


def test_private_job_not_shared(api):
    main.jobs["private-job"] = dict(
        stage="queued", private=True, tile_id=TILE["id"], created=time.monotonic()
    )
    assert api.post("/api/infer", json={"tile_id": TILE["id"]}).status_code == 429
    assert api.post("/api/uploads", json=dict(utc=TILE["utc"], radar=radar())).status_code == 429


def test_upload_validation(api, monkeypatch):
    for bad in [
        dict(utc="2024-08-11T14:01:10"),
        dict(reports=[["123", T, *ORIGIN, None, None, None]]),
        dict(radar=dict(radar(), pixels="oops")),
        dict(radar=dict(radar(), epsg=0)),
        dict(catalog_id=TILE["id"]),
        dict(reports=[[FIX[0], T + 20, *FIX[2:]]]),
    ]:
        body = dict(utc=TILE["utc"], radar=radar())
        body.update(bad)
        res = api.post("/api/uploads", json=body)
        assert res.status_code == 422 and FIX[0] not in res.text
    monkeypatch.setattr(main, "MAX_BODY", 64)
    assert api.post("/api/uploads", json=dict(utc=TILE["utc"], radar=radar())).status_code == 413
    assert api.post("/api/uploads", content=b"bad").status_code == 415


def test_gradio_upload_protocol(monkeypatch):
    requests = []
    body = json.dumps(dict(utc=TILE["utc"], radar=radar(), reports=[FIX]))
    tile, payload, tracks, count = main.parse_request(body, main.TILES)

    def handle(req):
        requests.append((req.method, req.url.path))
        if req.method == "POST":
            assert json.loads(req.content) == {"data": [payload]}
            assert json.loads(payload) == radar()
            return httpx.Response(200, json={"event_id": "abcd"})
        result = {
            "type": "FeatureCollection",
            "tile_id": "upload",
            "features": [],
            "bounds": TILE["bounds"],
            "preview": "UklGRgAAAABXRUJQ",
        }
        return httpx.Response(200, text="event: complete\ndata: " + json.dumps([result]) + "\n\n")

    real = httpx.AsyncClient
    monkeypatch.setattr(
        main.httpx, "AsyncClient", lambda **kw: real(transport=httpx.MockTransport(handle), **kw)
    )
    job = {}
    asyncio.run(main.worker(tile, job, (payload, tracks, count)))
    assert job["stage"] == "completed"
    assert requests == [
        ("POST", "/gradio_api/call/analyze_window"),
        ("GET", "/gradio_api/call/analyze_window/abcd"),
    ]
