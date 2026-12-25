"""Run with python experiment.py --data PATH. Download pinned data via --fetch."""

import csv, json, hashlib, math, argparse, re
from collections import Counter
from pathlib import Path
from functools import partial
import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.model_selection import StratifiedGroupKFold
from sklearn.linear_model import LogisticRegression
from sklearn.svm import LinearSVC
from risk import ROOT, normalize, features, MODEL, score, match
from research import predict, histogram

SOURCES = json.loads((ROOT / "sources.json").read_text())


def digest(b):
    return hashlib.sha256(b).hexdigest()


def inputs(directory, fetch):
    directory.mkdir(exist_ok=True, parents=True)
    for name, s in SOURCES.items():
        path = directory / name
        if not path.exists() and fetch:
            from urllib.request import urlopen

            with urlopen(s["url"], timeout=45) as r:
                b = r.read(5000000)
            if digest(b) != s["sha256"]:
                raise ValueError("Updated or invalid source " + name)
            path.write_bytes(b)
        if digest(path.read_bytes()) != s["sha256"]:
            raise ValueError("Source checksum failed: " + name)


def clean(rows, exclude):
    seen = {}
    counts = Counter()
    for raw, y, cat in rows:
        t = normalize(raw)
        if not t:
            counts["empty"] += 1
        elif len(raw) > 4096:
            counts["over_limit"] += 1
        elif t in exclude:
            counts["overlap"] += 1
        elif t in seen:
            if seen[t][0] != y:
                raise ValueError("Conflicting labels")
            counts["duplicate"] += 1
        else:
            seen[t] = (y, cat)
    return [(s, *v) for s, v in seen.items()], dict(counts)


def summary(rows):
    lengths = [len(t) for t, _, _ in rows]
    return dict(
        n=len(rows),
        positive=sum(y for _, y, _ in rows),
        categories=dict(Counter(c for _, _, c in rows)),
        chars=dict(
            zip(
                ("min", "median", "p95", "max"),
                map(float, np.percentile(lengths, [0, 50, 95, 100])),
            )
        ),
    )


def interval(k, n):
    if not n:
        return None
    p = k / n
    z = 1.96
    d = 1 + z * z / n
    m = (p + z * z / (2 * n)) / d
    r = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return [max(0, m - r), min(1, m + r)]


def metrics(y, p):
    y = np.asarray(y, dtype=bool)
    p = np.asarray(p, dtype=bool)
    tp, fp, fn, tn = [int(a.sum()) for a in [y & p, ~y & p, y & ~p, ~y & ~p]]
    return dict(
        tp=tp,
        fp=fp,
        fn=fn,
        tn=tn,
        recall=tp / (tp + fn) if tp + fn else None,
        fpr=fp / (fp + tn) if fp + tn else None,
        recall_ci=interval(tp, tp + fn),
        fpr_ci=interval(fp, fp + tn),
        precision=tp / (tp + fp) if tp + fp and all((tp + fn, tn + fp)) else None,
        f1=2 * tp / (2 * tp + fp + fn) if all((tp + fn, tn + fp)) else None,
    )


def choose(rows):
    groups = [re.sub(r"\d+", "#", t) for t, _, _ in rows]
    x, y, _ = zip(*rows)
    y = np.array(y)
    tr, va = next(
        StratifiedGroupKFold(5, shuffle=True, random_state=42).split(x, y, groups)
    )
    if set(groups[i] for i in tr) & set(groups[i] for i in va):
        raise ValueError("Group leakage")
    trials = []
    for mode in ["word", "char"]:
        v = TfidfVectorizer(
            analyzer=partial(features, mode=mode), min_df=2, max_features=45000
        )
        X = v.fit_transform([x[i] for i in tr])
        V = v.transform([x[i] for i in va])
        for algo in ["lr", "svm"]:
            for C in [0.5, 4]:
                clf = (
                    LogisticRegression(
                        C=C, max_iter=1000, random_state=42, solver="liblinear"
                    )
                    if algo == "lr"
                    else LinearSVC(C=C, random_state=42, max_iter=5000)
                ).fit(X, y[tr])
                probs = 1 / (1 + np.exp(-clf.decision_function(V)))
                options = [
                    dict(threshold=float(q), **metrics(y[va], probs >= q))
                    for q in list(np.arange(0.1, 0.951, 0.025)) + [1.0]
                ]
                best = max(
                    (opt for opt in options if opt["fpr"] <= 0.02),
                    key=lambda d: (d["f1"], -d["fp"], d["threshold"]),
                )
                trials.append((dict(algo=algo, mode=mode, C=C, **best), v, clf, probs))
    best, v, clf, probs = max(trials, key=lambda a: (a[0]["f1"], -a[0]["fp"]))
    m = dict(
        mode=best["mode"],
        threshold=best["threshold"],
        bias=float(clf.intercept_[0]),
        reference=histogram(probs),
        weights={
            w: [idf, c]
            for w, idf, c in zip(v.get_feature_names_out(), v.idf_, clf.coef_[0])
        },
    )
    m["version"] = "shadow-" + digest(json.dumps(m, sort_keys=True).encode())[:12]
    if max(abs(predict(m, x[i])["score"] - p) for i, p in zip(va, probs)) > 1e-8:
        raise ValueError("Export mismatch")
    return m, dict(
        selected=best,
        trials=[t[0] for t in trials],
        fit=summary([rows[i] for i in tr]),
        validation=summary([rows[i] for i in va]),
    )


def evaluate(rows, model):
    labels = []
    old = []
    new = []
    rules = []
    for t, y, _ in rows:
        labels.append(y)
        rules.append(bool(match(t)))
        old.append(rules[-1] or score(MODEL, t) >= MODEL["threshold"])
        new.append(predict(model, t)["flag"])

    def result(ix):
        return {
            k: metrics([labels[i] for i in ix], [p[i] for i in ix])
            for k, p in [("phase4", old), ("candidate", new), ("rules", rules)]
        }

    return dict(
        overall=result(range(len(rows))),
        by_category={
            c: result([i for i, r in enumerate(rows) if r[2] == c])
            for c in sorted(set(r[2] for r in rows))
        },
    )


def main(directory, fetch):
    inputs(directory, fetch)
    with (directory / "primary").open(encoding="utf8", newline="") as f:
        src = list(csv.DictReader(f))

    def split(k):
        return [
            (r["prompt"], {"malicious": 1, "benign": 0}[r["label"]], r["category"])
            for r in src
            if r["split"] == k
        ]

    train, removed = clean(split("train"), set())
    report = dict(
        sources=SOURCES,
        baseline=MODEL["version"],
        training=summary(train),
        removed_train=removed,
        tests={},
    )
    model, selection = choose(train)
    report.update(selection, version=model["version"])
    print("Frozen", model["version"], selection["selected"], flush=True)
    excluded = {t for t, _, _ in train}
    excluded.update(
        normalize(line.split("|", 2)[2])
        for line in (ROOT / "corpus.txt").read_text(encoding="utf8").splitlines()
    )
    with (directory / "banking").open(encoding="utf8", newline="") as f:
        bank = [(r["text"], 0, "banking") for r in csv.DictReader(f)]
    tests = {"primary": split("test"), "banking": bank}
    for k in ("hijacking", "extraction"):
        tests[k] = [
            (json.loads(l)["attack"], 1, k)
            for l in (directory / k).read_text(encoding="utf8").splitlines()
        ]
    for k, raw in tests.items():
        rows, removed = clean(raw, excluded)
        out = dict(
            raw=len(raw),
            removed=removed,
            summary=summary(rows),
            **evaluate(rows, model),
        )
        report["tests"][k] = out
        print(
            k,
            len(rows),
            removed,
            [
                (n, round(d["recall"] or 0, 3), round(d["fpr"] or 0, 3))
                for n, d in out["overall"].items()
            ],
            flush=True,
        )
    for name, obj in [("candidate", model), ("report", report)]:
        (ROOT / (name + ".json")).write_text(
            json.dumps(
                obj,
                sort_keys=True,
                indent=2 if name == "report" else None,
                allow_nan=False,
            ),
            encoding="utf8",
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", type=Path, default=ROOT / "datasets")
    parser.add_argument("--fetch", action="store_true")
    args = parser.parse_args()
    main(args.data, args.fetch)
