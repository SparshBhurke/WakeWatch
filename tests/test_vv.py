"""VV fallback and band-mask checks. No downloads, credentials or learned weights."""

import base64
import io
import json
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest
from PIL import Image

from deployment.render.app.uploads import check_output
from src import upload_radar
from src.features import vv_channels


def window(vh=-2300):
    a = np.full((2, 128, 128), -1500, dtype="<i2")
    a[0, 0, :] = -10000
    a[1] = vh
    return dict(
        width=128,
        height=128,
        bounds=[267000, 2080000, 268280, 2081280],
        epsg=32643,
        orbit="descending",
        product="copernicus",
        pixels=base64.b64encode(a).decode(),
    )


@pytest.mark.parametrize(
    ("missing", "value", "mode"),
    [
        (0, -2200, "dual"),
        (1, -2200, "dual"),
        (70, -2200, "sparse_vh"),
        (0, -3500, "weak_vh"),
        (128, -2200, "missing_vh"),
        (0, 0, "missing_vh"),
    ],
)
def test_coverage_and_switch(monkeypatch, missing, value, mode):
    vh = np.full((128, 128), value)
    vh[:, :missing] = -10000
    limits = [[-35, 0]] * 2 + [[-32, -13]]
    engine = SimpleNamespace(
        root=Path("."),
        limits=limits,
        net="dual",
        device="cpu",
        threshold=0.2,
        vv_model=lambda: ("vv", [[0, 1]] * 3, 0.35),
    )

    def segment(model, device, raw, mask, limits):
        assert model == ("dual" if mode == "dual" else "vv")
        assert np.isfinite(raw).all() and mask.sum() == 127 * 128
        p = np.zeros_like(mask, dtype="float32")
        p[32:34, 21:23] = 0.81
        return p

    monkeypatch.setattr(upload_radar, "segment", segment)
    result = upload_radar.predict_window(engine, window(vh))
    assert result["features"] == []
    q = result["quality"]
    assert q["reason"] == mode
    assert q["vh_filled_pixels"] == (127 if missing == 1 else 0)
    assert q["analyzed_pixels"] == 127 * 128 and q["rejected"] == {"small": 1}
    assert q["above_threshold"] == 4
    preview, heatmap = [
        Image.open(io.BytesIO(base64.b64decode(result[k]))) for k in ("preview", "heatmap")
    ]
    assert preview.size == heatmap.size
    assert heatmap.convert("RGBA").getpixel((50, 50))[-1] == 0
    check_output(json.loads(json.dumps(result)), {})
    with pytest.raises(ValueError):
        check_output(dict(result, heatmap="not-a-webp"), {})
    with pytest.raises(ValueError):
        check_output(dict(result, quality=dict(q, analyzed_pixels=q["grid_pixels"] + 1)), {})


def test_vv_normalization_ignores_invalid_pixels_and_offsets():
    x = np.random.default_rng(6).normal(-16, 2, (128, 128)).astype(np.float32)
    mask = x > -19
    other = np.where(mask, x + 4, -9999)
    np.testing.assert_allclose(vv_channels(x, mask), vv_channels(other, mask), atol=1e-4)


def test_mumbai_frozen_groups():
    rows = json.loads(Path("data/annotations/mumbai.json").read_text())["scenes"]
    days = [r["day"] for r in rows]
    assert "2024-12-02" not in days and len(days) == len(set(days))
    for split, n, positives, negatives in [
        ("train", 50, 7, 49),
        ("val", 12, 2, 12),
        ("test", 12, 2, 12),
    ]:
        subset = [r for r in rows if r["split"] == split]
        assert len(subset) == n
        assert sum("trace" in r for r in subset) == positives
        assert sum("negative" in r for r in subset) == negatives


def test_warp_never_uses_nodata_as_measurements():
    vh = np.full((128, 128), -2200)
    vh[:, 20:80] = -10000
    w = window(vh)
    w.update(epsg=4326, bounds=[72.8, 18.81, 72.812, 18.822])
    db, valid, grid = upload_radar.read_window(w, Path("."))
    assert grid["quality"]["paired_pixels"] == 68 * 127
    assert valid.sum() > (db[1] > -75).sum()
    np.testing.assert_allclose(db[0, valid], -15, atol=0.001)
    np.testing.assert_allclose(db[1, db[1] > -75], -22, atol=0.001)
