"""Offline release consistency and safety checks for the reproducibility workflow."""

import hashlib
import json
from pathlib import Path

import pytest

from src import reproduce
from src.matching import ROOT, run_match
from src.measurement import measure
from src.train import splits


def test_download_checksum(tmp_path):
    path = tmp_path / "sample"
    path.write_bytes(b"local file")
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    assert reproduce.verified("", path, digest) == path
    path.write_bytes(b"incomplete")
    with pytest.raises(ValueError, match="checksum"):
        reproduce.verified("", path, digest)


def test_leakage_rejected(tmp_path, monkeypatch):
    monkeypatch.setattr("src.train.TRAIN", tmp_path)
    (tmp_path / "public.json").write_text('[{"day":"20240313","split":"test"}]')
    (tmp_path / "local.json").write_text('[{"day":"2024-03-13","split":"train"}]')
    with pytest.raises(ValueError, match="leakage"):
        splits(local=True)


def test_current_catalog_and_suppression():
    tiles = json.loads((ROOT / "tiles.json").read_text())
    groups = {}
    for tile in tiles:
        assert groups.setdefault(tile["utc"][:10], tile["split"]) == tile["split"]
        assert not tile.get("validated")
        data = json.loads((ROOT / "saved" / (tile["id"] + ".json")).read_text())
        assert data["weights_sha256"] == reproduce.WEIGHTS
        result = run_match(data, tile)
        for f in result["features"]:
            assert f["properties"]["classification"] != "potential_dark_vessel"
    assert len(groups) == 8


def test_manual_reference_check():
    items = measure()
    assert len(items) == 2
    assert all(0 <= row["overlap_fraction"] <= 1 for row in items)
    assert any(item["split"] == "test" for item in items)
    expected = json.loads(Path("reports/measurement.json").read_text())
    for item, ref in zip(items, expected, strict=True):
        assert item["tile"] == ref["tile"]
        assert item["manual_span_m"] == pytest.approx(ref["manual_span_m"], abs=1)
        assert item["overlap_fraction"] == pytest.approx(ref["overlap_fraction"], abs=1e-5)
