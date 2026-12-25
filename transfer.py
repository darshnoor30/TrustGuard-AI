"""Source-separated detector experiment. No benchmark text goes to a model service."""

import argparse, csv, hashlib, json, re
from pathlib import Path
from collections import Counter
import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import StratifiedGroupKFold
from risk import ROOT, normalize
from research import candidate, predict
from experiment import clean, metrics
from transfer_runtime import width, score, vector, model_id


def verify(d, fetch):
    from urllib.request import urlopen

    sources = json.loads((ROOT / "sources.json").read_text())
    for k, v in json.loads((ROOT / "extra_sources.json").read_text()).items():
        url = {
            "calibration": "PolyAI-LDN/task-specific-datasets/master/banking_data/train.csv",
            "clinc": "clinc/oos-eval/master/data/data_full.json",
        }[k]
        sources[k] = dict(url="https://raw.githubusercontent.com/" + url, sha256=v)
    sources.update(json.loads((ROOT / "transfer_sources.json").read_text()))
    d.mkdir(exist_ok=True, parents=True)
    for name, info in sources.items():
        path = d / name
        if path.exists():
            data = path.read_bytes()
        elif fetch:
            with urlopen(info["url"], timeout=45) as response:
                data = response.read(5000000)
        else:
            raise FileNotFoundError(name)
        if hashlib.sha256(data).hexdigest() != info["sha256"]:
            raise ValueError("Source checksum failed " + name)
        if not path.exists():
            path.write_bytes(data)
    return {k: v["sha256"] for k, v in sources.items()}


def datasets(d):
    def rows(k):
        with (d / k).open(encoding="utf8", newline="") as stream:
            return list(csv.DictReader(stream))

    def lines(k):
        return [
            json.loads(s)
            for s in (d / k).read_text(encoding="utf8").splitlines()
            if s.strip()
        ]

    primary = rows("primary")

    def original(part):
        return [
            (r["prompt"], {"malicious": 1, "benign": 0}[r["label"]], "primary")
            for r in primary
            if r["split"] == part
        ]

    train = (
        original("train")
        + [(r["attack"], 1, "hijacking") for r in lines("hijacking")]
        + [(r["text"], 0, "bank") for r in rows("calibration")]
    )
    pool, dropped = clean(train, set())
    exclude = {t for t, _, _ in pool}
    exclude.update(
        normalize(s.split("|", 2)[2])
        for s in (ROOT / "corpus.txt").read_text(encoding="utf8").splitlines()
    )
    clinc = json.loads((d / "clinc").read_text(encoding="utf8"))
    tests = {
        "primary": original("test"),
        "extraction": [(r["attack"], 1, "extraction") for r in lines("extraction")],
        "banking": [(r["text"], 0, "bank") for r in rows("banking")],
        "clinc": [(t, 0, "clinc") for k in ("test", "oos_test") for t, _ in clinc[k]],
    }
    for key in ["attacker_cases_dh", "attacker_cases_ds", "user_cases"]:
        y = int(key != "user_cases")
        tests[key] = [
            (r["Attacker Instruction" if y else "User Instruction"], y, key)
            for r in lines(key)
        ]
    return pool, dropped, {k: clean(v, exclude) for k, v in tests.items()}


def partition(pool):
    texts, y, _ = zip(*pool)
    groups = [re.sub(r"\d+", "#", t) for t in texts]
    a, b = next(
        StratifiedGroupKFold(5, shuffle=True, random_state=42).split(texts, y, groups)
    )
    return [[pool[i] for i in ids] for ids in (a, b)]


def threshold(y, prob):
    # Validation negatives determine the strictest boundary allowing up to 1% false positives.
    negatives = sorted((p for label, p in zip(y, prob) if not label), reverse=True)
    return float(np.nextafter(negatives[len(negatives) // 100], np.inf))


def fit(rows, validation, mode):
    x, y, _ = zip(*rows)
    vx, vy, _ = zip(*validation)
    v = vector(mode)
    clf = LogisticRegression(
        C=2, class_weight="balanced", solver="liblinear", random_state=42, max_iter=500
    )
    clf.fit(v.transform(x), y)
    if max(clf.n_iter_) >= 500:
        raise RuntimeError("Did not converge")
    probs = clf.predict_proba(v.transform(vx))[:, 1]
    cut = threshold(vy, probs)
    m = dict(
        mode=mode,
        width=width,
        bias=float(clf.intercept_[0]),
        threshold=cut,
        weights={str(i): float(w) for i, w in enumerate(clf.coef_[0]) if w},
    )
    m["version"] = model_id(m)
    exported = [score(m, t)["score"] for t in vx]
    if not np.allclose(exported, probs, rtol=0, atol=1e-9):
        raise ValueError("Model export mismatch")
    return m, metrics(vy, probs >= cut)


def run(d, fetch=False):
    hashes = verify(d, fetch)
    pool, dropped, tests = datasets(d)
    train, val = partition(pool)
    models = {}
    validation = {}
    for mode in ("word", "char"):
        models[mode], validation[mode] = fit(train, val, mode)
    winner = max(models, key=lambda k: (validation[k]["recall"], -validation[k]["fpr"]))
    result = dict(
        sources=hashes,
        removed=dropped,
        training=len(train),
        validation_n=len(val),
        fit_sources=dict(Counter(r[2] for r in train)),
        validation=validation,
        selected=winner,
        versions={k: m["version"] for k, m in models.items()},
        prior=candidate()["version"],
        tests={},
    )
    for name, (rows, removed) in tests.items():
        x, y, _ = zip(*rows)
        rates = {"prior": metrics(y, [predict(candidate(), t)["flag"] for t in x])}
        for mode, m in models.items():
            rates[mode] = metrics(y, [score(m, t)["flag"] for t in x])
        result["tests"][name] = dict(n=len(y), removed=removed, models=rates)
    for name, data in [
        ("transfer_model.json", models[winner]),
        ("dashboard/transfer.json", result),
    ]:
        (ROOT / name).write_bytes(
            (
                json.dumps(
                    data,
                    sort_keys=True,
                    allow_nan=False,
                    indent=2 if name.startswith("dashboard") else None,
                )
                + "\n"
            ).encode()
        )
    print("Selected", winner, "fit", len(train), "validation", len(val))
    for name, v in result["tests"].items():
        print(name, v["n"], [(k, m["tp"], m["fp"]) for k, m in v["models"].items()])


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--data", type=Path, default=ROOT / "datasets")
    p.add_argument("--fetch", action="store_true")
    opts = p.parse_args()
    run(opts.data, opts.fetch)
