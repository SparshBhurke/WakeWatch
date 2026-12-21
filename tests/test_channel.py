"""Offline integrity checks for the expanded Channel Islands study."""

import json
from collections import Counter
from itertools import combinations
from pathlib import Path

import numpy as np
import pytest

from src.adapt import epoch_order, fingerprint, inputs
from src.channel import BASE, MANIFEST, group_split, inventory
from src.channel_eval import uncertainty
from src.evaluate import Stats
from src.survey import scenes


def test_population_and_split():
    catalog = scenes()
    assert Counter(k[:4] for k in catalog) == {"2022": 59, "2023": 59, "2024": 51}
    rows = inventory()
    assert len(rows) == 309 and sum(r["positive"] for r in rows) == 60
    excluded = json.loads((BASE / "channel-v2-excluded.json").read_text())
    assert len(excluded) == 53 and not set(excluded).intersection(r["id"] for r in rows)
    for r in rows:
        scene = catalog[r["id"].split("_")[0]]
        assert r["scene"] == scene["scene"] and r["day"] == scene["utc"][:10]
        assert scene["epsg"] == 32611
    for a, b in combinations(rows, 2):
        if a["scene"] == b["scene"]:
            assert any(abs(a["transform"][i] - b["transform"][i]) >= 5120 for i in [2, 5])
    locked = {
        t["utc"][:10]: t["split"] for t in json.loads(Path("data/demo/tiles.json").read_text())
    }
    # UEIKAP dates shared with the 2024 RTC inventory.
    locked.update(
        {"2024-03-08": "train", "2024-03-20": "train", "2024-04-01": "val", "2024-04-13": "train"}
    )
    mapping = group_split(rows, locked)
    assert all(mapping[r["day"]] == r["split"] for r in rows)


def test_same_day_leakage_is_rejected(tmp_path):
    records = json.loads(MANIFEST.read_text())
    a, b = next((a, b) for a, b in combinations(records, 2) if a["day"] == b["day"])
    b["split"] = "val" if a["split"] == "train" else "train"
    path = tmp_path / "invalid.json"
    path.write_text(json.dumps(records))
    with pytest.raises(ValueError, match="leakage"):
        inventory(path)


def test_normalization_and_balancing():
    data = np.random.default_rng(90).normal(-18, 3, size=(3, 32, 32)).astype("float32")
    valid = np.ones((32, 32), bool)
    valid[0] = False
    x = inputs(data, valid, None, "chip_percentiles")
    y = inputs(data + 7, valid, None, "chip_percentiles")
    assert x == pytest.approx(y, abs=1e-5)
    assert np.all(x[:, 0, :] == 0.5)
    batch = epoch_order(["w1", "w2"], list(range(9)), ["p1", "p2"], 2)
    assert len(batch) == 18 and sorted(batch[1::2]) == list(range(9))
    assert set(batch[::2]) == {"w1", "w2", "p1", "p2"}


def test_no_predictions_bootstrap():
    blank = Stats()
    blank.add(np.zeros((32, 32)), np.zeros((32, 32)), 0.5)
    result = uncertainty({"day": blank})
    assert result["event_precision"] == dict(defined=0, bounds=None)


def test_reports_use_frozen_manifest():
    for path in Path("reports/channel-v2").glob("*.json"):
        if path.name not in {"test.json", "val.json"}:
            continue
        report = json.loads(path.read_text())
        assert fingerprint() == report["fingerprint"]
        expected = {r["id"] for r in inventory() if r["split"] == report["split"]}
        for key in ("release", "contrast_only", "adapted"):
            assert {c["id"] for c in report[key]["chips"]} == expected
            values = report[key]["overall"]
            assert all(
                report[key]["passed"][k] == (values[k] >= v) for k, v in report["goals"].items()
            )


def test_flips_keep_pixel_locations_and_reject_compact_noise():
    import torch

    from src.channel_eval import clean, predict_batch

    x = torch.randn(2, 3, 32, 32)
    assert torch.allclose(predict_batch(torch.nn.Identity(), x, True), x[:, 0].sigmoid())
    p = np.zeros((120, 120), dtype=np.float32)
    p[10:60, 10:60] = 0.9
    p[66:70, 20:100] = 0.8
    p[75, 20:100] = 0.95
    keep = clean(p, np.ones_like(p, bool), 0.5)
    assert np.count_nonzero(keep) == 320 and keep[67, 50] == pytest.approx(0.8)
    assert p[15, 15] > 0.8


def test_geotiff_export(tmp_path):
    import rasterio

    from src.channel_review import export_mask

    row = inventory()[0]
    mask = np.zeros((512, 512), np.uint8)
    mask[0, :] = 255
    p = np.zeros_like(mask, dtype=np.float32)
    p[90:100, 180] = 0.9
    export_mask(tmp_path, row, p, mask, 0.5)
    with rasterio.open(tmp_path / (row["id"] + ".tif")) as ds:
        assert ds.crs.to_epsg() == 32611
        assert list(ds.transform)[:6] == row["transform"]
        b = ds.read(1)
        assert (b[0, 1], b[90, 180], b[123, 12]) == (255, 1, 0)
