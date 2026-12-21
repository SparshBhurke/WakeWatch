import asyncio
import json

import httpx
import pytest
from fastapi.testclient import TestClient

from deployment.render.app import main

KEY = "20240811T14_0"


def test_project_and_dashboard():
    with TestClient(main.app) as c:
        home = c.get("/")
        assert home.status_code == 200
        assert 'href="/dashboard"' in home.text
        assert 'href="/dashboard?tile=' + KEY + '"' in home.text
        dashboard = c.get("/dashboard", params={"tile": KEY})
        assert dashboard.status_code == 200
        assert 'id="map"' in dashboard.text and 'href="/"' in dashboard.text
        for asset in ("project.css", "project.js", "ocean.webp"):
            assert c.get("/static/" + asset).status_code == 200
        for crop in ("20230606T14_0", "20241010T01_0", "20230606T14_1"):
            for ext in ("webp", "png"):
                assert c.get(f"/static/examples/{crop}.{ext}").status_code == 200
        result = c.get(f"/api/tiles/{KEY}/saved").json()
        properties = result["features"][0]["properties"]
        assert f"{properties['wake_length_m']:,} m" in home.text
        assert f"{properties['ais_distance_m']} m" in home.text


def test_walkthrough_seeking():
    with TestClient(main.app) as c:
        chunk = c.get("/demo.mp4", headers={"Range": "bytes=0-31"})
        assert chunk.status_code == 206
        assert chunk.headers["content-type"] == "video/mp4"
        assert chunk.headers["content-range"].startswith("bytes 0-31/")
        assert len(chunk.content) == 32 and b"ftyp" in chunk.content


def test_catalog():
    with TestClient(main.app) as c:
        assert c.get("/health").json()["ok"]
        assert len(c.get("/api/tiles").json()) == 20
        assert c.get("/api/tiles/" + KEY + "/saved").json()["mode"] == "saved"
        assert c.get("/api/jobs/expired").status_code == 404
        assert c.post("/api/infer", json={"tile_id": "missing"}).status_code == 404
        assert c.post("/api/infer", json={"tile_id": "../test"}).status_code == 422
        assert (
            c.get("/api/tiles", headers={"Origin": "https://example.org"}).headers.get(
                "access-control-allow-origin"
            )
            is None
        )
        for k, t in main.TILES.items():
            main.validate(json.loads((main.SAVED / (k + ".json")).read_text()), t)


def test_queue(monkeypatch):
    main.jobs.clear()
    main.submissions.clear()

    async def fake(t, j):
        await asyncio.sleep(0.08)
        return {"type": "FeatureCollection", "tile_id": t["id"], "features": []}

    monkeypatch.setattr(main, "predict", fake)
    with TestClient(main.app) as c:
        a = c.post("/api/infer", json={"tile_id": KEY})
        b = c.post("/api/infer", json={"tile_id": KEY})
        assert a.json() == b.json() and b.status_code == 202
        assert c.post("/api/infer", json={"tile_id": "20240425T14_0"}).status_code == 429
        import time

        for _ in range(100):
            data = c.get("/api/jobs/" + a.json()["job_id"]).json()
            if data["stage"] == "completed":
                break
            time.sleep(0.01)
        assert data["result"]["mode"] == "live"


@pytest.mark.parametrize(
    "scenario,expected",
    [
        ("quota", "quota"),
        ("timeout", "timed out"),
        ("malformed", "valid result"),
        ("success", "completed"),
    ],
)
def test_gradio_protocol(monkeypatch, scenario, expected):
    posts = []

    def handle(req):
        if req.method == "POST":
            posts.append(req.url.path)
            if scenario == "quota":
                return httpx.Response(429)
            if scenario == "timeout":
                raise httpx.ReadTimeout("simulated")
            return httpx.Response(200, json={"event_id": "abcdef"})
        payload = {
            "type": "FeatureCollection",
            "features": [],
            "tile_id": KEY if scenario == "success" else "wrong",
        }
        return httpx.Response(200, text="event: complete\ndata: " + json.dumps([payload]) + "\n\n")

    real = httpx.AsyncClient
    monkeypatch.setattr(
        main.httpx, "AsyncClient", lambda **kw: real(transport=httpx.MockTransport(handle), **kw)
    )
    job = {}
    asyncio.run(main.worker(main.TILES[KEY], job))
    assert expected in job.get("error", job["stage"])
    assert posts == ["/gradio_api/call/predict"]
