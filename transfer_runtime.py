"""Sparse hashed features. Exported JSON contains no raw vocabulary."""

import hashlib, json, math
from functools import lru_cache, partial
from collections import Counter
from risk import features, normalize, ROOT
from sklearn.feature_extraction.text import HashingVectorizer
from sklearn.utils import murmurhash3_32

width = 65536


def model_id(m):
    payload = {k: v for k, v in m.items() if k != "version"}
    return hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()[:16]


def vector(mode):
    return HashingVectorizer(
        analyzer=partial(features, mode=mode),
        alternate_sign=False,
        n_features=width,
        norm="l2",
    )


@lru_cache(maxsize=1)
def load():
    m = json.loads((ROOT / "transfer_model.json").read_text(encoding="utf8"))
    report = json.loads((ROOT / "dashboard/transfer.json").read_text(encoding="utf8"))
    if (
        m["version"] != model_id(m)
        or m["version"] != report["versions"][report["selected"]]
        or m["width"] != width
    ):
        raise ValueError("Detector and report mismatch")
    return m


def score(m, text, explain=False):
    terms = Counter(features(normalize(text), m["mode"]))
    buckets = Counter()
    keys = {}
    for term, n in terms.items():
        keys[term] = str(abs(murmurhash3_32(term)) % width)
        buckets[keys[term]] += n
    norm = math.sqrt(sum(v * v for v in buckets.values())) or 1
    impacts = {t: n * m["weights"].get(keys[t], 0) / norm for t, n in terms.items()}
    margin = m["bias"] + math.fsum(impacts.values())
    prob = 1 / (1 + math.exp(-max(-500, min(500, margin))))
    result = dict(score=prob, flag=prob >= m["threshold"], version=m["version"])
    if explain:
        result.update(
            mode=m["mode"],
            threshold=m["threshold"],
            bias=m["bias"],
            margin=margin,
            contributions=[
                dict(feature=t[:60], impact=v)
                for t, v in sorted(impacts.items(), key=lambda x: -abs(x[1]))[:8]
                if v
            ],
        )
    return result
