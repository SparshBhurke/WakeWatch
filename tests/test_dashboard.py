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
