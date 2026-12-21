"""Shared preprocessing for training, local evaluation and the Space."""

import numpy as np
from scipy.ndimage import uniform_filter


def lee(db, valid, enl=4.4):
    power = np.where(valid, 10 ** (np.clip(db, -80, 50) / 10), 0).astype("float64")
    w = uniform_filter(valid.astype("float64"), 3).clip(1 / 9)
    mean = uniform_filter(power, 3) / w
    var = (uniform_filter(power**2, 3) / w - mean**2).clip(0)
    gain = ((var - mean**2 / enl) / ((1 + 1 / enl) * var + 1e-20)).clip(0, 1)
    return (10 * np.log10((mean + gain * (power - mean)).clip(1e-10))).astype("float32")


def channels(vv, vh, valid):
    return np.stack([vv, lee(vv, valid), vh]).astype("float32")


def normalize(raw, valid, limits):
    lo, hi = np.array(limits, dtype="float32").T[:, :, None, None]
    result = ((raw - lo) / (hi - lo).clip(0.001)).clip(0, 1)
    result[:, ~valid] = 0.5
    return result


def starts(n, size=512, stride=384):
    if n < size:
        raise ValueError("Chip shorter than 512 pixels")
    return sorted(set(range(0, n - size + 1, stride)) | {n - size})


def windows(shape):
    for y in starts(shape[0]):
        for x in starts(shape[1]):
            yield y, x
