"""Portable lab-only detector. Scores are never authorizations."""
import hashlib
import json
from functools import lru_cache

import numpy as np
from scipy.special import expit

from risk import ROOT, normalize
from transfer_runtime import vector, width


def checksum(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def matrix(texts, mode):
    from scipy.sparse import hstack
    if mode == "both":
        return hstack([vector(k).transform(texts) for k in ("word", "char")], format="csr")
    if mode not in ("word", "char"):
        raise ValueError("Unknown representation")
    return vector(mode).transform(texts)


def restore(path, digest):
    if checksum(path) != digest:
        raise ValueError("Unexpected detector artifact")
    with np.load(path, allow_pickle=False) as raw:
        mode = str(raw["mode"])
        weights = raw["weights"]
        bias, scale, offset, threshold = map(float, raw["params"])
    if (mode not in ("both", "char", "word")
            or weights.shape != (width * (2 if mode == "both" else 1),)
            or not np.isfinite(weights).all()
            or not np.isfinite([bias, scale, offset, threshold]).all()
            or scale <= 0 or not 0 < threshold <= 1):
        raise ValueError("Invalid calibrated detector")
    weights.setflags(write=False)
    return mode, weights, bias, scale, offset, threshold


@lru_cache(maxsize=1)
def load():
    report = json.loads((ROOT / "dashboard/calibrated.json").read_text())
    return restore(ROOT / "calibrated.npz", report["sha256"])


def probabilities(model, texts):
    mode, weights, bias, scale, offset, _ = model
    return expit((matrix(texts, mode) @ weights + bias) * scale + offset)


@lru_cache(maxsize=1)
def paired():
    report = json.loads((ROOT / "dashboard/paired.json").read_text())
    return restore(ROOT / "paired.npz", report["sha256"])


def explain(text, *, use_pairs=False):
    mode, weights, bias, scale, offset, threshold = paired() if use_pairs else load()
    x = matrix([normalize(text)], mode)
    impacts = x.data * weights[x.indices] * scale
    base = bias * scale + offset
    score = float(expit(base + impacts.sum()))
    parts = []
    for feature in ("word", "char"):
        if mode in ("both", feature):
            first = width if mode == "both" and feature == "char" else 0
            mask = (x.indices >= first) & (x.indices < first + width)
            parts.append(dict(channel=feature, log_odds=float(impacts[mask].sum())))
    return dict(score=score, threshold=threshold, flagged=score >= threshold,
                base_log_odds=base, contributions=parts, advisory_only=True)
