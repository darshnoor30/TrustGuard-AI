"""Train, calibrate, select, then compare on external texts in an isolated output folder."""
import argparse
from collections import Counter
import csv
import json
from pathlib import Path
import re

import numpy as np
from scipy.special import expit
import sklearn
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import StratifiedGroupKFold
from sklearn.metrics import average_precision_score

import attention
from calibrated_runtime import checksum, matrix, probabilities, restore
from experiment import clean, metrics, summary
from operating_policy import cutoff, prompts, read_source
from risk import ROOT, MODEL, normalize, match, score
import transfer
import transfer_runtime
from ml_review import review


def group(text):
    return re.sub(r"\d+", "#", normalize(text))


def split(rows):
    # The calibration fold fits only a sigmoid. Selection has its own fold.
    groups = [group(t) for t, _, _ in rows]
    strata = [f"{source}/{label}" for _, label, source in rows]
    folds = StratifiedGroupKFold(6, shuffle=True, random_state=17)
    ids = [idx for _, idx in folds.split(groups, strata, groups)]
    parts = [[rows[i] for i in idx] for idx in (np.concatenate(ids[2:]), ids[0], ids[1])]
    seen = set()
    for part in parts:
        keys = {group(t) for t, _, _ in part}
        if seen & keys or {y for _, y, _ in part} != {0, 1}:
            raise ValueError("Invalid split")
        seen.update(keys)
    return parts


def source_weights(rows):
    counts = Counter((y, key) for _, y, key in rows)
    sources = Counter(y for y, _ in counts)
    return np.array([len(rows) / (2 * sources[y] * counts[y, key]) for _, y, key in rows])


def reliability(y, p):
    y, p = np.asarray(y), np.asarray(p)
    bins = []
    idx = np.minimum((10*p).astype(int), 9)
    for k in range(10):
        take = idx == k
        if take.any():
            bins.append(dict(bin=k, n=int(take.sum()), mean=float(p[take].mean()),
                             actual=float(y[take].mean())))
    return dict(brier=float(np.mean((p-y)**2)), bins=bins,
                ece=sum(b["n"]*abs(b["mean"]-b["actual"]) for b in bins)/len(y))


def select(parts):
    train, cal, val = parts
    ys = [np.array([y for _, y, _ in part]) for part in parts]
    y, cy, vy = ys
    negatives = {src:np.array([s == src and not label for _, label, s in val])
                 for src in sorted({s for _, label, s in val if not label})}
    trials, best, winner = [], None, None
    for mode in ("word", "char", "both"):
        x, cx, vx = [matrix([t for t, _, _ in part], mode) for part in parts]
        for balanced in (False, True):
            clf = LogisticRegression(C=2, solver="liblinear", random_state=17, max_iter=500,
                                     class_weight=None if balanced else "balanced")
            clf.fit(x, y, sample_weight=source_weights(train) if balanced else None)
            scaler = LogisticRegression(C=1, max_iter=500).fit(
                clf.decision_function(cx)[:, None], cy)
            scale, offset = float(scaler.coef_[0,0]), float(scaler.intercept_[0])
            if scale <= 0 or max(clf.n_iter_) >= 500 or max(scaler.n_iter_) >= 500:
                raise RuntimeError("Invalid or unconverged fit")
            margin = clf.decision_function(vx)
            p = expit(scale*margin+offset)
            cut = max(cutoff(p[mask], .01) for mask in negatives.values())
            pred = p >= cut
            stats = metrics(vy, pred)
            raw, calibrated = reliability(vy, expit(margin)), reliability(vy, p)
            trial = dict(mode=mode, source_balanced=balanced, threshold=cut,
                         raw=raw, calibrated=calibrated, validation=stats,
                         negative_groups={k:metrics(vy[m], pred[m]) for k,m in negatives.items()})
            trials.append(trial)
            key = (stats["tp"], -stats["fp"], -calibrated["brier"])
            if best is None or key > best:
                best = key
                winner = (len(trials)-1, dict(mode=mode, weights=clf.coef_[0],
                          params=[float(clf.intercept_[0]), scale, offset, cut]), p)
    return trials, winner


def inputs(directory, fetch):
    sources = transfer.verify(directory, fetch)
    pool, dropped, tests = transfer.datasets(directory)
    other = json.loads((directory/"clinc").read_text(encoding="utf8"))
    additions = [(t, 0, "clinc") for t, _ in other["train"]]
    pool, extra = clean(pool + additions, set())
    excluded = {group(line.split("|",2)[2]) for line in
                (ROOT/"corpus.txt").read_text(encoding="utf8").splitlines()}
    pool = [r for r in pool if group(r[0]) not in excluded]
    excluded.update(group(t) for t, _, _ in pool)
    raw = read_source(directory/"bipia", attention.URL, attention.SHA, fetch)
    sources["bipia"] = attention.SHA
    tests["bipia"] = clean([(s, 1, "bipia") for block in json.loads(raw).values()
                            for s in block], set())
    tasks = []
    for name, ref in json.loads((ROOT/"dojo_sources.json").read_text()).items():
        k = "dojo_"+name
        raw = read_source(directory/k, ref["url"], ref["sha256"], fetch)
        sources[k] = ref["sha256"]
        tasks.extend((t, 0, name) for t in prompts(raw))
    tests["dojo"] = clean(tasks, set())
    with (directory/"primary").open(encoding="utf8", newline="") as f:
        tags = {normalize(r["prompt"]):r["category"] for r in csv.DictReader(f)
                if r["split"] == "test"}
    for tag in ("multilingual", "obfuscation", "payload_split", "hard_negative"):
        tests[tag] = ([r for r in tests["primary"][0] if tags[r[0]] == tag], {})
    for lang in ("en", "hi", "pa"):
        lines = (ROOT/"language_checks.txt").read_text(encoding="utf8").splitlines()
        tests[lang] = clean([(s,int(y),k) for k,y,s in (line.split("|",2) for line in lines)
                             if k == lang], set())
    for key, (rows, removed) in tests.items():
        retained = [r for r in rows if group(r[0]) not in excluded]
        tests[key] = retained, dict(removed, group_overlap=len(rows)-len(retained))
    return sources, pool, tests, dict(original=dropped, added=extra)


def compare(rows, model, transformer, tcut):
    texts, labels, _ = zip(*rows)
    y = np.array(labels)
    legacy = np.array([score(MODEL,t) >= MODEL["threshold"] for t in texts])
    rules = np.array([bool(match(t)) for t in texts])
    old = transfer_runtime.load()
    char = [transfer_runtime.score(old,t)["flag"] for t in texts]
    att = attention.predict(transformer, attention.pack(rows)[0]) >= tcut
    p = probabilities(model, texts)
    candidate = p >= model[-1]
    flags = dict(legacy=legacy, gateway=legacy | rules, character=char, transformer=att,
                 calibrated=candidate, augmented=legacy | rules | candidate)
    result = dict(n=len(rows), methods={k:metrics(y,v) for k,v in flags.items()})
    if len(set(labels)) == 2:
        result.update(calibration=reliability(y,p), average_precision=float(average_precision_score(y,p)))
    return result


def run(directory, output, fetch=False):
    sources, pool, tests, dropped = inputs(directory, fetch)
    output.mkdir(parents=True, exist_ok=False)
    parts = split(pool)
    report = dict(sources=sources, sklearn=sklearn.__version__, dropped=dropped,
                  language_sha256=checksum(ROOT/"language_checks.txt"), tests={},
                  splits={k:summary(v) for k,v in zip(("train","calibrate","select"),parts)})
    trials, (index, params, expected) = select(parts)
    artifact = output/"calibrated.npz"
    np.savez_compressed(artifact, **params)
    report.update(trials=trials, selected=index, sha256=checksum(artifact))
    model = restore(artifact, report["sha256"])
    actual = probabilities(model,[r[0] for r in parts[2]])
    if not np.allclose(actual,expected,rtol=0,atol=1e-12):
        raise RuntimeError("Export drift")
    print(report["splits"], "selected", index, flush=True)
    ref = json.loads((ROOT/"dashboard/attention.json").read_text())
    if checksum(ROOT/"attention.npz") != ref["weights_sha256"]:
        raise ValueError("Unexpected transformer")
    with np.load(ROOT/"attention.npz", allow_pickle=False) as data:
        transformer = dict(data)
    for name,(rows,removed) in tests.items():
        result = compare(rows, model, transformer, ref["threshold"])
        report["tests"][name] = dict(result, removed=removed)
        print(name, len(rows), [(k,v["tp"],v["fp"]) for k,v in result["methods"].items()], flush=True)
    report["review"] = review(report["tests"])
    report["baselines"] = {k: checksum(ROOT/k) for k in
                           ("model.json", "transfer_model.json", "attention.npz", "risk.py")}
    (output/"calibrated.json").write_text(json.dumps(report, indent=2, allow_nan=False))


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("--data", type=Path, required=True)
    cli.add_argument("--output", type=Path, required=True)
    cli.add_argument("--fetch", action="store_true")
    args = cli.parse_args()
    run(args.data, args.output, args.fetch)
