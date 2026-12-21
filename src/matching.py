"""Standard-library matching for Render. All geodetic angles in degrees, UTC in seconds."""

import math
import sqlite3
from collections import defaultdict
from contextlib import closing
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "data" / "demo"


def delta(a, b):
    return (b[0] - a[0]) * 111320 * math.cos(math.radians((a[1] + b[1]) / 2)), (
        b[1] - a[1]
    ) * 110950


def distance(a, b):
    return math.hypot(*delta(a, b))


def circular(a, b):
    return abs((a - b + 180) % 360 - 180)


def at_time(track, t):
    """Reject extrapolation and large jumps. Work in the scene's local tangent plane."""
    before = [p for p in track if p["t"] <= t]
    after = [p for p in track if p["t"] >= t]
    if not before or not after:
        return None
    a, b = before[-1], after[0]
    gap = b["t"] - a["t"]
    dx, dy = delta((a["x"], a["y"]), (b["x"], b["y"]))
    if gap > 300 or math.hypot(dx, dy) > 40 * gap + 40:
        return None
    f = (t - a["t"]) / gap if gap else 0
    cog = a["course"] if a["course"] is not None and 0 <= a["course"] < 360 else None
    if math.hypot(dx, dy) > 45:
        cog = math.degrees(math.atan2(dx, dy)) % 360
    return {
        "pos": [a[k] + f * (b[k] - a[k]) for k in ("x", "y")],
        "gap": gap,
        "course": cog,
        "speed": a["speed"],
        "length": a["length"],
        "mmsi": a["mmsi"],
        "vessel_type": a["vessel_type"],
    }


def load_tracks(utc, db=ROOT / "ais.db"):
    t = datetime.fromisoformat(utc.replace("Z", "+00:00")).timestamp()
    if not db.is_file():
        return [], []
    with closing(sqlite3.connect(db.resolve().as_uri() + "?mode=ro", uri=True)) as con:
        con.row_factory = sqlite3.Row
        grouped = defaultdict(list)
        for r in con.execute(
            "SELECT * FROM points WHERE t BETWEEN ? AND ? ORDER BY t", (t - 300, t + 300)
        ):
            grouped[r["mmsi"]].append(r)
        others = con.execute(
            "SELECT DISTINCT date(t,'unixepoch'),round(x,2),round(y,2),mmsi FROM points WHERE abs(t-?)>86400",
            (t,),
        ).fetchall()
    return interpolate_tracks(grouped, t), others


def interpolate_tracks(grouped, t):
    valid = []
    for track in grouped.values():
        p = at_time(track, t)
        if p:
            p["continuous"] = (
                len(track) >= 6
                and p["gap"] <= 120
                and track[0]["t"] <= t - 120
                and track[-1]["t"] >= t + 120
            )
            valid.append(p)
    return valid


def assign(cost):
    """Minimum cost rectangular assignment. Caller includes one dummy per detection."""
    if not cost:
        return []
    n, m = len(cost), len(cost[0])
    if n > m:
        raise ValueError("Need at least as many columns as rows")
    u, v = [0.0] * (n + 1), [0.0] * (m + 1)
    p, way = [0] * (m + 1), [0] * (m + 1)
    for i in range(1, n + 1):
        p[0] = i
        j = 0
        used = [False] * (m + 1)
        best = [math.inf] * (m + 1)
        while p[j]:
            used[j] = True
            row = p[j]
            step = math.inf
            for k in range(1, m + 1):
                if used[k]:
                    continue
                d = cost[row - 1][k - 1] - u[row] - v[k]
                if d < best[k]:
                    best[k], way[k] = d, j
                if best[k] < step:
                    step, next_col = best[k], k
            for k in range(m + 1):
                if used[k]:
                    u[p[k]] += step
                    v[k] -= step
                else:
                    best[k] -= step
            j = next_col
        while j:
            prev = way[j]
            p[j] = p[prev]
            j = prev
    cols = [-1] * n
    for j, row in enumerate(p[1:]):
        if row:
            cols[row - 1] = j
    return cols


def coverage(origin, tracks, history):
    near = [a for a in tracks if distance(origin, a["pos"]) <= 15000 and a.get("continuous")]
    days = {d for d, x, y, _ in history if distance(origin, (x, y)) <= 15000}
    return len(near) >= 2 and len(days) >= 2, len(near), len(days)


def classify(features, tracks, history, validated=False):
    costs = []
    for feature in features:
        p = feature["properties"]
        row = []
        for a in tracks:
            d = distance(p["origin"], a["pos"])
            angle = (
                circular(p["heading_deg"], a["course"])
                if p.get("heading_deg") is not None and a["course"] is not None
                else None
            )
            row.append(
                d / 300 + (angle / 60 if angle is not None else 0.2) + a["gap"] / 600
                if d <= 1000
                else 100.0
            )
        costs.append(row + [2.0] * len(features))
    for i, (feature, col) in enumerate(zip(features, assign(costs))):
        p = feature["properties"]
        adequate, near, days = coverage(p["origin"], tracks, history)
        candidates = sorted((costs[i][j], j) for j in range(len(tracks)) if costs[i][j] < 100)
        a = tracks[col] if col < len(tracks) else None
        d = distance(p["origin"], a["pos"]) if a else None
        angle = (
            circular(p["heading_deg"], a["course"])
            if a and p.get("heading_deg") is not None and a["course"] is not None
            else None
        )
        tied = len(candidates) > 1 and candidates[1][0] - candidates[0][0] < 0.35
        contested = a and any(
            j != i and costs[j][col] < costs[i][col] + 0.35 for j in range(len(features))
        )
        p.update(
            ais_coverage="adequate" if adequate else "limited",
            nearby_tracks=near,
            history_days=days,
            ais_distance_m=round(d) if a else None,
            ais_match=None,
        )
        if not p.get("origin_reliable"):
            status, reason = "ambiguous", "The wake origin is uncertain."
        elif (
            a
            and d <= 300
            and (angle is None or angle <= 30)
            and not tied
            and not contested
            and a["gap"] <= 180
        ):
            status, reason = (
                "matched",
                "Unique position and compatible course within the matching thresholds.",
            )
            p["ais_match"] = {k: a[k] for k in ("mmsi", "pos", "speed", "course", "length", "gap")}
        elif candidates:
            status, reason = (
                "ambiguous",
                "Nearby AIS evidence is inconsistent or admits multiple assignments.",
            )
        elif not adequate:
            status, reason = (
                "insufficient_data",
                "Local AIS continuity or historical coverage is insufficient.",
            )
        elif not validated or p["wake_confidence"] < 0.80:
            status, reason = (
                "insufficient_data",
                "Wake confidence has not passed the local validation gate.",
            )
        elif p.get("inside_sanctuary") is not True or p.get("boundary_uncertain", True):
            status, reason = (
                "ambiguous",
                "Origin is outside the study area or too close to its boundary.",
            )
        else:
            status, reason = (
                "potential_dark_vessel",
                "No plausible AIS association despite local coverage. Review required.",
            )
        p.update(
            ais_status="unmatched" if status == "potential_dark_vessel" else status,
            classification=status,
            reason=reason,
        )
    return features


def run_match(fc, tile, db=ROOT / "ais.db"):
    tracks, history = load_tracks(tile["utc"], db)
    return attach_matches(fc, tile, tracks, history)


def attach_matches(fc, tile, tracks, history):
    classify(fc["features"], tracks, history, validated=tile.get("validated", False))
    w, s, e, n = tile["bounds"]
    fc["ais"] = [
        {k: v for k, v in a.items() if k != "continuous"}
        for a in tracks
        if w - 0.01 < a["pos"][0] < e + 0.01 and s - 0.01 < a["pos"][1] < n + 0.01
    ]
    fc.update(utc=tile["utc"], tile_id=tile["id"], scene=tile["scene"], ais_available=bool(tracks))
    return fc
