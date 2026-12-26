"""Optional Chromium integration tests. Serve the actual client with in-process FastAPI."""

import json
from urllib.parse import urlsplit

import pytest
from fastapi.testclient import TestClient

from deployment.render.app.main import app


@pytest.fixture
def page():
    playwright = pytest.importorskip("playwright.sync_api")
    with playwright.sync_playwright() as driver, TestClient(app) as client:
        try:
            browser = driver.chromium.launch(channel="chrome")
        except playwright.Error:
            browser = driver.chromium.launch()
        tab = browser.new_page(
            viewport={"width": 1440, "height": 900}, has_touch=True, reduced_motion="reduce"
        )
        errors = []
        tab.on("pageerror", lambda exc: errors.append(str(exc)))

        def serve(route):
            request = route.request
            url = urlsplit(request.url)
            if url.hostname != "wake.test" or request.method != "GET":
                route.abort()
                return
            response = client.get(url.path)
            route.fulfill(
                status=response.status_code,
                body=response.content,
                content_type=response.headers.get("content-type", "application/octet-stream"),
            )

        tab.route("**/*", serve)
        tab.set_default_timeout(5000)
        tab.goto("http://wake.test/dashboard")
        tab.wait_for_selector("#export:enabled")
        yield tab
        browser.close()
        assert not errors


def test_radar_comparison_and_download(page):
    page.click('[data-view="radar"]')
    assert not page.locator(".beacon").count()
    page.click('[data-view="compare"]')
    page.focus("#split")
    page.keyboard.press("ArrowRight")
    assert page.input_value("#split") == "41"
    assert "polygon" in page.locator(".leaflet-marker-pane").evaluate("el => el.style.clipPath")
    page.click('[data-view="analysis"]')
    assert page.locator(".beacon").is_visible()
    page.click("#showAIS")
    assert not page.locator(".boat").count()
    page.click("#reset")
    assert page.locator(".boat").is_visible()
    with page.expect_download() as saved:
        page.click("#export")
    result = json.loads(saved.value.path().read_bytes())
    assert result["mode"] == "saved"
    assert result["features"][0]["properties"]["ais_distance_m"] == 201


def test_mobile_scene_picker_and_evidence(page):
    page.set_viewport_size({"width": 390, "height": 844})
    page.tap(".beacon")
    assert page.locator("#sheet.peek").is_visible()
    page.tap("#sizePanel")
    page.tap(".inspect")
    assert not page.locator("#sheet").is_visible()
    page.tap("#fit")
    page.tap('[data-panel="layers"]')
    page.tap("#showWake")
    assert not page.locator(".beacon").count()
    page.tap("#reset")
    page.tap("#sheet [data-close]")
    page.tap("#mobileChoose")
    page.tap("#withWakes")
    assert page.locator("#catalog button").count() == 5
    page.select_option("#orbit", "descending")
    page.fill("#search", "Tile 13")
    page.tap("#catalog button")
    page.wait_for_selector("#export:enabled")
    assert page.url.endswith("?tile=20240904T14_0")
    assert page.locator(".cluster").count() > 0
    page.locator(".beacon").nth(1).tap()
    assert "300 m" in page.locator("#sheet .metric-grid").inner_text()
    page.set_viewport_size({"width": 1280, "height": 800})
    page.wait_for_selector(".right .metric-grid")
    assert not page.locator("#sheet").is_visible()


def test_upload_window_and_ais_in_browser(page, tmp_path):
    import base64
    import csv
    from pathlib import Path

    import numpy as np
    import rasterio
    from rasterio.transform import from_origin

    raster = tmp_path / "test.tif"
    with rasterio.open(
        raster,
        "w",
        driver="GTiff",
        width=256,
        height=256,
        count=2,
        dtype="float32",
        crs="EPSG:32611",
        transform=from_origin(229520, 3790800, 10, 10),
        compress="deflate",
    ) as f:
        for band in (1, 2):
            f.write(np.full((256, 256), -10 * band, "float32"), band)
    page.click("#openUpload")
    page.set_input_files("#rasterFile", raster)
    # Selecting a CSV immediately must not cancel the TIFF metadata worker.
    page.set_input_files(
        "#aisFile", {"name": "empty.csv", "mimeType": "text/csv", "buffer": b"id,lat,lon\n1,5,6\n"}
    )
    page.wait_for_selector("#rasterInfo")
    page.click("#windowName")
    page.fill("#windowWidth", "128")
    page.fill("#offsetX", "24")
    page.fill("#acquired", "2024-08-11T14:01:10")
    page.click("#submitUpload")
    page.wait_for_selector("#uploadError")
    assert "MMSI" in page.inner_text("#uploadError")
    sample = Path("deployment/render/static/ais-example.csv")
    page.set_input_files("#aisFile", sample)
    # Inspect the browser's numeric payload without contacting a Space.
    page.route("**/api/uploads", lambda route: route.fulfill(status=422, json={"detail": "test"}))
    with page.expect_request("**/api/uploads") as event:
        page.click("#submitUpload")
    sent = event.value.post_data_json
    radar = sent["radar"]
    assert raster.name not in event.value.post_data
    assert radar["bounds"] == [229760, 3788240, 231040, 3790800]
    assert radar["width"] == 128
    pixels = np.frombuffer(base64.b64decode(radar["pixels"]), dtype="<i2").reshape(2, -1)
    assert (pixels[0] == -1000).all() and (pixels[1] == -2000).all()
    assert len(sent["reports"]) == len(list(csv.DictReader(sample.read_text().splitlines())))


@pytest.mark.parametrize("paired", [False, True])
def test_browser_keeps_vv_when_vh_is_missing(page, tmp_path, paired):
    import base64

    import numpy as np
    import rasterio
    from rasterio.transform import from_origin

    page.set_viewport_size({"width": 390, "height": 844})
    page.click("#openUpload")
    for pol in ["VV", "VH"] if paired else ["VV"]:
        path = tmp_path / f"test_{pol}_(Raw).tiff"
        with rasterio.open(
            path,
            "w",
            driver="GTiff",
            width=128,
            height=128,
            count=1,
            dtype="float32",
            crs="EPSG:32643",
            transform=from_origin(267000, 2081280, 10, 10),
        ) as t:
            values = np.full((128, 128), 0.01 if pol == "VH" else 0.1, dtype=np.float32)
            if pol == "VH":
                values[:64] = 0
            t.write(values, 1)
        page.set_input_files("#rasterFile" if pol == "VV" else "#vhFile", path)
        page.wait_for_selector("#rasterInfo")
    assert page.input_value("#units") == "linear"
    page.fill("#acquired", "2024-12-02T01:03:41")
    page.route("**/api/uploads", lambda route: route.fulfill(status=422, json={"detail": "test"}))
    with page.expect_request("**/api/uploads") as event:
        page.click("#submitUpload")
    radar = event.value.post_data_json["radar"]
    assert radar["product"] == "copernicus"
    a = np.frombuffer(base64.b64decode(radar["pixels"]), dtype="<i2").reshape(2, 128, 128)
    assert (a[0] == -1000).all() and (a[1, :64] == -10000).all()
    assert (a[1, 64:] == (-2000 if paired else -10000)).all()
