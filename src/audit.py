"""Replay saved wake polygons and remove selected AIS tracks without retraining."""

import json
from copy import deepcopy

from .acquire import dump
from .matching import ROOT, circular, classify, load_tracks, run_match


def audit():
    tiles = json.loads((ROOT / "tiles.json").read_text())
    summary = []
    for tile in tiles:
        data = json.loads((ROOT / "saved" / (tile["id"] + ".json")).read_text())
        tracks, history = load_tracks(tile["utc"])
        original = run_match(data, tile)
        for feature in original["features"]:
            props = feature["properties"]
            item = dict(
                tile=tile["id"],
                inside=props["inside_sanctuary"],
                status=props["classification"],
                score=props["wake_confidence"],
                length_m=props["wake_length_m"],
                speed_kn=props["speed_estimate_kn"],
            )
            if props["ais_match"]:
                a = props["ais_match"]
                reduced = [r for r in tracks if r["mmsi"] != a["mmsi"]]
                test = classify(deepcopy(original["features"]), reduced, history)
                held = next(
                    q["properties"] for q in test if q["properties"]["origin"] == props["origin"]
                )
                item.update(
                    distance_m=props["ais_distance_m"],
                    heading_error_deg=round(circular(a["course"], props["heading_deg"]), 1),
                    removed_track_status=held["classification"],
                    reassigned=bool(held["ais_match"]),
                )
                if tile["id"] == "20240811T14_0":
                    dump("reports/example.geojson", original)
            summary.append(item)
    results = dict(
        features=summary,
        scenes=len({t["scene"] for t in tiles}),
        days=len({t["utc"][:10] for t in tiles}),
        with_ais=sum(bool(load_tracks(t["utc"])[0]) for t in tiles),
    )
    dump("reports/associations.json", results)
    return results


if __name__ == "__main__":
    print(audit())
