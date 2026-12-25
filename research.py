"""Portable Phase 5 shadow model. No unpickling or raw text logging."""

import json, math
from collections import Counter
from risk import ROOT, features, normalize
from functools import lru_cache


@lru_cache(maxsize=1)
def candidate():
    return json.loads((ROOT / "candidate.json").read_text(encoding="utf8"))


def predict(model, text, explain=False):
    counts = Counter(features(normalize(text), model["mode"]))
    parts = []
    norm = 0.0
    for term, n in counts.items():
        item = model["weights"].get(term)
        if item:
            idf, w = item
            tf = n * idf
            norm += tf * tf
            parts.append((term, tf * w))
    scale = math.sqrt(norm) or 1.0
    margin = model["bias"] + sum(x for _, x in parts) / scale
    score = 1 / (1 + math.exp(-max(-500, min(500, margin))))
    result = dict(
        score=score, flag=score >= model["threshold"], version=model["version"]
    )
    if explain:
        result["contributions"] = [
            dict(feature=t, impact=round(w / scale, 5))
            for t, w in sorted(parts, key=lambda x: -abs(x[1]))[:6]
        ]
        result.update(bias=model["bias"], margin=margin, threshold=model["threshold"])
    return result


def histogram(scores):
    h = [0] * 10
    for s in scores:
        h[min(9, int(s * 10))] += 1
    return h


def monitor(events, model):
    scores = []
    for e in reversed(events):
        row = e.get("risk", {}).get("shadow")
        if row and row["version"] == model["version"]:
            scores.append(row["score"])
            if len(scores) == 200:
                break
    a = model["reference"]
    b = histogram(scores)
    out = dict(n=len(scores), reference=a, observed=b, status="collecting", psi=None)
    if len(scores) >= 50:
        p = [(x + 0.5) / (sum(a) + 5) for x in a]
        q = [(x + 0.5) / (sum(b) + 5) for x in b]
        psi = sum((x - y) * math.log(x / y) for x, y in zip(p, q))
        out.update(
            psi=round(psi, 4), status="review" if psi >= 0.2 else "within threshold"
        )
    return out
