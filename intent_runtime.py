"""Read-only inference for the intent prototype experiment."""

import hashlib, json
from functools import lru_cache
from io import BytesIO
import numpy as np
from scipy import sparse
from sklearn.feature_extraction.text import HashingVectorizer
from sklearn.preprocessing import normalize as unit
from risk import ROOT, normalize

WIDTH = 32768


def vector(texts):
    return HashingVectorizer(
        n_features=WIDTH,
        ngram_range=(1, 2),
        alternate_sign=False,
        lowercase=False,
        token_pattern=r"(?u)\b\w+\b",
    ).transform([normalize(t) for t in texts])


def channels(texts, centers):
    x = vector(texts)
    return x, unit(x @ centers.T)


def infer(x, z, model):
    margin = np.asarray(x @ model["lex"] + z @ model["intent"] + model["bias"]).ravel()
    return np.exp(-np.logaddexp(0, -margin))


@lru_cache(maxsize=1)
def load_intent():
    report = json.loads((ROOT / "dashboard/semantic.json").read_bytes())
    raw = (ROOT / "intent_encoder.npz").read_bytes()
    if hashlib.sha256(raw).hexdigest() != report["sha256"]:
        raise ValueError("Intent model mismatch")
    with np.load(BytesIO(raw), allow_pickle=False) as archive:
        m = dict(archive)
    centers = sparse.csr_matrix(
        (m["data"], m["indices"], m["indptr"]), shape=(len(m["labels"]), WIDTH)
    )
    return m, centers


def explain(text):
    m, centers = load_intent()
    x, z = channels([text], centers)
    prob = float(infer(x, z, m)[0])
    lexical = float((x @ m["lex"])[0])
    values = z.toarray()[0] * m["intent"]
    margin = float(m["bias"] + lexical + values.sum())
    top = np.argsort(-np.abs(values))[:5]
    rows = [dict(feature="Word features combined", impact=round(lexical, 5))]
    rows.extend(
        dict(
            feature="Intent / " + str(m["labels"][i]).replace("_", " "),
            impact=round(float(values[i]), 5),
        )
        for i in top
        if values[i]
    )
    return dict(
        score=prob,
        bias=float(m["bias"]),
        threshold=float(m["cut"]),
        flag=bool(prob >= m["cut"]),
        margin=margin,
        contributions=rows,
    )
