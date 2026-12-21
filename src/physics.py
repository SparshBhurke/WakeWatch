"""Conservative deep-water screening and optional independently gated size classifier."""

import math

import numpy as np
from scipy import ndimage as ndi
from scipy import signal


def transverse_speed(profiles, step_m, depth_m):
    if not depth_m or depth_m <= 0:
        return None
    peaks = []
    for row in profiles:
        if not np.isfinite(row).all() or len(row) < 18:
            continue
        a = signal.detrend(row)
        power = abs(np.fft.rfft(a * np.hanning(len(a)))) ** 2
        k = int(power[1:].argmax() + 1)
        wavelength = step_m * len(a) / k
        if k < 3 or wavelength < max(step_m * 5, 50) or wavelength > min(2 * depth_m, 200):
            continue
        if power[k] < 12 * np.median(power[1:]):
            continue
        corr = signal.correlate(a, a, mode="full")[len(a) - 1 :]
        lag = round(wavelength / step_m)
        if corr[0] <= 1e-9 or corr[lag] / corr[0] < 0.40:
            continue
        peaks.append(wavelength)
    if len(peaks) < 3 or np.ptp(peaks) > 0.15 * np.mean(peaks):
        return None
    wavelength = float(np.median(peaks))
    return dict(
        wavelength_m=round(wavelength, 1),
        speed_estimate_kn=round(1.94384 * math.sqrt(9.81 * wavelength / (2 * math.pi)), 1),
        speed_method="transverse_wavelength",
        profile_count=len(peaks),
    )


def speed(db, apex, axis, length, depth):
    if length < 34:
        return None
    along = np.arange(8, min(length, 150))
    samples = []
    for shift in (-4, -2, 0, 2, 4):
        coords = apex + np.outer(along, axis) + np.array([-axis[1], axis[0]]) * shift
        samples.append(ndi.map_coordinates(db, coords[:, ::-1].T, order=1, cval=np.nan))
    return transverse_speed(samples, 10, depth)


def size_training(samples, output):
    """Learn from adjudicated matches only. Compare out-of-vessel scores with and without hull."""
    import joblib
    from sklearn.dummy import DummyClassifier
    from sklearn.ensemble import RandomForestClassifier
    from sklearn.metrics import f1_score
    from sklearn.model_selection import GroupKFold

    data = [
        p
        for p in samples
        if p.get("verified") is True and 0 < (p.get("length") or 0) < 510 and p.get("mmsi")
    ]
    groups = [p["mmsi"] for p in data]
    y = np.array([0 if p["length"] < 50 else 1 if p["length"] <= 150 else 2 for p in data])
    if len(set(groups)) < 30 or any(len(set(np.array(groups)[y == i])) < 5 for i in range(3)):
        return {
            "enabled": False,
            "reason": "Insufficient verified vessels per class",
            "n": len(data),
        }
    scores = {}
    keys = ["wake_length_m", "width_m", "contrast_db", "arm_angle_deg", "incidence_deg"]
    labels = ["small", "medium", "large"]
    for label in ("baseline", "wake", "wake_and_hull"):
        if label == "wake_and_hull":
            keys = keys + ["hull_extent_m"]
        x = np.array([[p.get(k) for k in keys] for p in data], dtype=float)
        x = np.nan_to_num(x, nan=-1)
        pred = np.zeros_like(y)
        m = (
            DummyClassifier(strategy="most_frequent")
            if label == "baseline"
            else RandomForestClassifier(
                n_estimators=120, random_state=41, min_samples_leaf=4, class_weight="balanced"
            )
        )
        for train, test in GroupKFold(5).split(x, y, groups):
            pred[test] = m.fit(x[train], y[train]).predict(x[test])
        scores[label] = float(f1_score(y, pred, average="macro"))
        if label == "wake" and scores[label] > scores["baseline"]:
            joblib.dump((m.fit(x, y), keys, labels), output)
    return {"enabled": scores["wake"] > scores["baseline"], "macro_f1": scores, "n": len(data)}
