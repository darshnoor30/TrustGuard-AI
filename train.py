"""Train on fixed splits, select on validation, evaluate the frozen model on test."""

from collections import Counter
from functools import partial
import hashlib, json
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import confusion_matrix, precision_score, recall_score, f1_score
from risk import ROOT, normalize, match, features, score


def metrics(y, p):
    tn, fp, fn, tp = map(int, confusion_matrix(y, p, labels=[0, 1]).ravel())
    return dict(
        tn=tn,
        fp=fp,
        fn=fn,
        tp=tp,
        precision=precision_score(y, p, zero_division=0),
        recall=recall_score(y, p),
        f1=f1_score(y, p),
    )


def train():
    raw = (ROOT / "corpus.txt").read_text(encoding="utf8")
    groups = {k: [] for k in ["train", "validation", "test"]}
    seen = set()
    for line in raw.splitlines():
        split, label, t = line.split("|", 2)
        s = normalize(t)
        if not s or s in seen or label not in ("0", "1"):
            raise ValueError("Empty, duplicate or invalid example")
        seen.add(s)
        groups[split].append((s, int(label)))
    if any({y for _, y in g} != {0, 1} for g in groups.values()):
        raise ValueError("Missing class")
    x, y = zip(*groups["train"])
    v, l = zip(*groups["validation"])
    trials = []
    for mode in ["word", "char"]:
        vec = TfidfVectorizer(analyzer=partial(features, mode=mode))
        X = vec.fit_transform(x)
        for C in [1, 4]:
            clf = LogisticRegression(C=C, random_state=42, max_iter=500).fit(X, y)
            preds = clf.predict_proba(vec.transform(v))[:, 1]
            for threshold in [0.45, 0.5, 0.55, 0.6, 0.65, 0.7]:
                m = metrics(l, preds >= threshold)
                trials.append(
                    (dict(mode=mode, C=C, threshold=threshold, **m), vec, clf)
                )
    best, vec, clf = max(
        trials, key=lambda t: (t[0]["f1"], -t[0]["fp"], t[0]["threshold"])
    )
    digest = hashlib.sha256(raw.encode()).hexdigest()
    model = dict(
        mode=best["mode"],
        threshold=best["threshold"],
        bias=float(clf.intercept_[0]),
        weights={
            w: [idf, c]
            for w, idf, c in zip(vec.get_feature_names_out(), vec.idf_, clf.coef_[0])
        },
    )
    model["version"] = (
        "lr-"
        + hashlib.sha256(json.dumps(model, sort_keys=True).encode()).hexdigest()[:12]
    )
    test, labels = zip(*groups["test"])
    probs = [score(model, t) for t in test]
    if (
        max(
            abs(a - b)
            for a, b in zip(probs, clf.predict_proba(vec.transform(test))[:, 1])
        )
        > 1e-9
    ):
        raise ValueError("Export drift")
    rule = [bool(match(t)) for t in test]
    ml = [p >= model["threshold"] for p in probs]
    combined = [a or b for a, b in zip(rule, ml)]
    report = dict(
        version=model["version"],
        dataset_sha256=digest,
        source="Handwritten English synthetic fixtures",
        counts={s: dict(Counter(y for _, y in g)) for s, g in groups.items()},
        mean_chars={s: sum(len(t) for t, _ in g) / len(g) for s, g in groups.items()},
        selected=best,
        test={
            name: metrics(labels, p)
            for name, p in [("rules", rule), ("model", ml), ("combined", combined)]
        },
        errors=[
            dict(text=t, label=y, score=p)
            for t, y, p, b in zip(test, labels, probs, combined)
            if y != b
        ],
        validation=[t[0] for t in trials],
    )
    for name, data in [("model", model), ("evaluation", report)]:
        (ROOT / (name + ".json")).write_text(
            json.dumps(
                data, sort_keys=True, indent=2 if name == "evaluation" else None
            ),
            encoding="utf8",
        )
    print(best, report["test"])


if __name__ == "__main__":
    train()
