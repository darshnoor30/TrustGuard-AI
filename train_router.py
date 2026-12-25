"""Small intent router. No executable serialized model is loaded by the gateway."""

import json, hashlib
from pathlib import Path
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from risk import normalize, features
from functools import partial

ROOT = Path(__file__).resolve().parent


def train():
    raw = (ROOT / "intents.txt").read_text(encoding="utf8")
    labels, phrases = zip(*(s.split("|", 1) for s in raw.splitlines() if s.strip()))
    x = list(map(normalize, phrases))
    if len(set(x)) != len(x):
        raise ValueError("Duplicate training example")
    vec = TfidfVectorizer(analyzer=partial(features, mode="word"))
    mat = vec.fit_transform(x)
    clf = LogisticRegression(C=12, random_state=42, max_iter=500).fit(mat, labels)
    model = dict(
        labels=list(clf.classes_),
        bias=list(clf.intercept_),
        training_sha256=hashlib.sha256(raw.encode()).hexdigest(),
        weights={
            k: [idf, *coeff]
            for k, idf, coeff in zip(vec.get_feature_names_out(), vec.idf_, clf.coef_.T)
        },
    )
    from agent import classify

    for text, probs in zip(x, clf.predict_proba(mat)):
        _, _, actual = classify(text, model)
        if max(abs(p - q) for p, q in zip(probs, actual)) > 1e-8:
            raise RuntimeError("export drift")
    (ROOT / "router.json").write_text(
        json.dumps(model, sort_keys=True), encoding="utf8"
    )
    print(
        "Verified export on",
        len(x),
        "training examples,",
        len(model["labels"]),
        "classes",
    )


if __name__ == "__main__":
    train()
