import json

import numpy as np
import pytest
from affine import Affine
from pyproj import Transformer
from scipy.optimize import linear_sum_assignment
from shapely.geometry import Point, shape

from src.dataset import cvat, label_yolo
from src.evaluate import events
from src.features import lee, normalize, windows
from src.inference import wake_features
from src.matching import (
    ROOT,
    assign,
    at_time,
    circular,
    classify,
    load_tracks,
    run_match,
)
from src.physics import size_training, transverse_speed


def test_georeference():
    for tile in json.loads((ROOT / "tiles.json").read_text()):
        aff = Affine(*tile["transform"])
        f = Transformer.from_crs(4326, tile["epsg"], always_xy=True)
        xy = f.transform(*tile["center"])
        assert np.linalg.norm(np.array(~aff @ xy) - [448, 448]) < 1.5
        assert f.transform(*f.transform(*xy, direction="INVERSE")) == pytest.approx(xy, abs=0.05)


def test_processing():
    a = np.full((25, 25), -17.0)
    valid = np.ones_like(a, bool)
    valid[:, 0] = False
    a[:, 0] = -9999
    assert np.allclose(lee(a, valid)[:, 1:], -17)
    n = normalize(np.stack([a, a, a]), valid, [[-20, -10]] * 3)
    assert n[:, 0, 0].tolist() == [0.5] * 3 and n.min() >= 0 and n.max() <= 1
    cover = np.zeros((1050, 896))
    for y, x in windows(cover.shape):
        cover[y : y + 512, x : x + 512] += 1
    assert cover.min() == 1 and cover.max() > 1


def test_annotation_priorities(tmp_path):
    p = tmp_path / "annotations.xml"
    raw = np.zeros((3, 512, 512))
    valid = np.ones((512, 512), dtype=bool)
    np.savez(tmp_path / "a.npz", raw=raw, valid=valid)
    (tmp_path / "a.json").write_text(
        json.dumps(dict(split="train", utc="2024-01-10", orbit="ascending"))
    )
    p.write_text(
        '<annotations><image name="b.png"/><image name="a.png" width="512" height="512"><tag label="reviewed"/><polygon label="uncertain" points="1,1;1,4;5,1"/><polygon label="kelvin_arm" points="0,0;100,0;0,100"/></image></annotations>'
    )
    assert len(cvat(p, tmp_path, tmp_path)) == 1
    m = np.load(tmp_path / "local/a.npz")["mask"]
    assert (m[2, 2], m[30, 30], m[250, 250]) == (255, 1, 0)
    assert label_yolo("0 0 0 0 1 1 0").sum() == 0


def test_geometry():
    z = np.zeros((512, 512), np.float32)
    z[248:258, 85:341] = 0.98
    db = np.full((2, 512, 512), -20, np.float32)
    db[0, 248:258, 85:341] = -26
    db[0, 248:258, 350:365] = 0
    t = dict(epsg=32611, orbit="ascending", transform=[10, 0, 270000, 0, -10, 3780000])
    f = wake_features(z, db, np.ones_like(z, bool), t, Point(272000, 3778000).buffer(5000), 0.5)
    assert len(f) == 1 and shape(f[0]["geometry"]).is_valid
    p = f[0]["properties"]
    assert 2500 <= p["wake_length_m"] <= 2600
    assert p["heading_deg"] == pytest.approx(90, abs=2)
    assert p["inside_sanctuary"] and p["speed_estimate_kn"] is None


def test_physics():
    wave = np.sin(np.arange(90) * 2 * np.pi / 6)
    assert transverse_speed([wave] * 4, 10, 180)["speed_estimate_kn"] == pytest.approx(
        18.8, abs=0.1
    )
    for profiles, depth in [
        ([wave] * 4, 5),
        ([wave] * 4, None),
        ([wave] * 2, 180),
        ([np.zeros(90)] * 3, 100),
    ]:
        assert transverse_speed(profiles, 10, depth) is None
    assert size_training([], None)["enabled"] is False


def test_interpolation():
    a = dict(
        mmsi="001234567", t=10, x=-119.0, y=34.0, speed=10, course=90, length=50, vessel_type="70"
    )
    b = dict(a, t=70, x=-118.996)
    assert at_time([a, b], 40)["pos"] == pytest.approx([-118.998, 34.0])
    assert at_time([a, b], 100) is None
    assert at_time([a, dict(b, t=380)], 60) is None
    assert at_time([a, dict(b, x=-114.0)], 60) is None
    assert circular(355, 5) == 10


def test_hungarian():
    rng = np.random.default_rng(41)
    for n in range(1, 22):
        arr = rng.random((n, n + 4))
        assert arr[np.arange(n), assign(arr.tolist())].sum() == pytest.approx(
            arr[linear_sum_assignment(arr)].sum()
        )


def test_coverage_and_suppression():
    ref = [-119.5, 34.11]

    def vessel(x):
        return dict(
            pos=[x, 34.11], mmsi="999", speed=15, course=80, length=100, gap=60, continuous=True
        )

    def example():
        return dict(
            properties=dict(
                origin=ref,
                origin_reliable=True,
                heading_deg=85,
                wake_confidence=0.91,
                inside_sanctuary=True,
                boundary_uncertain=False,
            )
        )

    tracks = [vessel(-119.501), vessel(-119.53), vessel(-119.55)]
    history = [("2024-09-01", *ref, "002"), ("2024-09-04", *ref, "003")]

    def check(a, h=history, enabled=True):
        return classify([example()], a, h, enabled)[0]["properties"]["classification"]

    assert check(tracks) == "matched"
    assert check(tracks[1:]) == "potential_dark_vessel"
    assert check(tracks[1:], enabled=False) == "insufficient_data"
    assert check(tracks[1:], []) == "insufficient_data"
    assert check([]) == "insufficient_data"
    assert check(tracks + [vessel(-119.499)]) == "ambiguous"
    assert all(
        f["properties"]["classification"] == "ambiguous"
        for f in classify([example(), example()], tracks, history, True)
    )


def test_archive_real_data():
    scenes = json.loads((ROOT / "tiles.json").read_text())
    assert len(scenes) == 20
    days = {}
    for tile in scenes:
        assert days.setdefault(tile["utc"][:10], tile["split"]) == tile["split"]
        result = run_match(json.loads((ROOT / "saved" / (tile["id"] + ".json")).read_text()), tile)
        assert all(
            f["properties"]["classification"] != "potential_dark_vessel" for f in result["features"]
        )
        for f in result["features"]:
            assert shape(f["geometry"]).is_valid
            if f["properties"]["ais_match"]:
                assert f["properties"]["ais_distance_m"] <= 300
    assert not load_tracks("2024-01-01T00:00:00Z")[0]


def test_event_metrics():
    x = np.zeros((100, 100), bool)
    x[12:19, 11:80] = 1
    assert events(x, x) == (1, 1, 1)
    assert events(~x, x) == (0, 1, 1)
