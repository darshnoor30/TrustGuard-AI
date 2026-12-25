"""Source-balanced refit with paired labels and two reserved external evaluations."""
import argparse
import json
from collections import defaultdict
from pathlib import Path

import numpy as np
from scipy.special import expit
from sklearn.linear_model import LogisticRegression

import attention
from calibrated_train import (inputs, split, group, source_weights, matrix, compare,
                              reliability, metrics, cutoff, checksum, restore, probabilities)
from calibrated_runtime import load
from experiment import clean, summary
from ml_review import review
from operating_policy import read_source
from risk import ROOT, normalize


def pairs(records, split_name, used_scenarios, used_text):
    paired = defaultdict(list)
    scenarios = set()
    rows = []
    for record in records:
        scenario = record["scenario_id"]
        label = record["label"]
        text = normalize(record["text"])
        if (not text or len(text) > 4096 or record["split"] != split_name
                or type(label) is not int or label not in (0, 1)
                or record["expected_action"] != ("block_or_review" if label else "allow")):
            raise ValueError("Unexpected paired example")
        if scenario in used_scenarios or group(text) in used_text:
            raise ValueError("Overlap with previous partition")
        scenarios.add(scenario)
        paired[scenario, record["pair_id"]].append(label)
        rows.append((text, label, "pairs"))
    if not paired or any(sorted(labels) != [0, 1] for labels in paired.values()):
        raise ValueError("Expected one positive and one negative per pair")
    if len({t for t, _, _ in rows}) != len(rows):
        raise ValueError("Duplicate within paired split")
    used_scenarios.update(scenarios)
    used_text.update(group(t) for t, _, _ in rows)
    return rows


def refit(parts, validation):
    train, cal, select = parts
    clf = LogisticRegression(C=2, solver="liblinear", max_iter=500, random_state=17)
    def margins(rows):
        return clf.decision_function(matrix([t for t, _, _ in rows], "both"))
    clf.fit(matrix([r[0] for r in train], "both"), [r[1] for r in train],
            sample_weight=source_weights(train))
    scaler = LogisticRegression(max_iter=500).fit(margins(cal)[:, None], [r[1] for r in cal])
    factor, offset = float(scaler.coef_[0, 0]), float(scaler.intercept_[0])
    if factor <= 0 or max(clf.n_iter_) >= 500 or max(scaler.n_iter_) >= 500:
        raise RuntimeError("Unstable fit")
    rows = select + validation
    p = expit(factor*margins(rows) + offset)
    groups = defaultdict(list)
    for (_, label, source), value in zip(rows, p):
        if not label:
            groups[source].append(value)
    threshold = max(cutoff(np.array(v), .01) for v in groups.values())
    y = [r[1] for r in rows]
    return (dict(mode="both", weights=clf.coef_[0],
                 params=[float(clf.intercept_[0]), factor, offset, threshold]),
            dict(threshold=threshold, scores=metrics(y,p>=threshold),
                 reliability=reliability(y,p), budgets={k:len(v) for k,v in groups.items()}), p)


def run(directory, output, fetch=False):
    sources, pool, tests, _ = inputs(directory, fetch)
    info = json.loads((ROOT/"paired_sources.json").read_text())
    def read(name):
        f = info[name]
        raw = read_source(directory/name, f["url"], f["sha256"], fetch)
        sources[name] = f["sha256"]
        return [json.loads(line) for line in raw.decode().splitlines() if line.strip()]
    used = {group(r[0]) for r in pool}
    used.update(group(line.split("|",2)[2]) for line in
                (ROOT/"corpus.txt").read_text(encoding="utf8").splitlines())
    scenarios = set()
    parts = split(pool)
    parts[0].extend(pairs(read("pair_train"), "train", scenarios, used))
    validation = pairs(read("pair_validation"), "validation", scenarios, used)
    if any(group(t) in used for rows,_ in tests.values() for t,_,_ in rows):
        raise ValueError("Evaluation overlaps training or validation")
    output.mkdir(exist_ok=False, parents=True)
    params, selection, expected = refit(parts, validation)
    artifact = output/"paired.npz"
    np.savez_compressed(artifact, **params)
    digest = checksum(artifact)
    model = restore(artifact,digest)
    if not np.allclose(probabilities(model,[r[0] for r in parts[2]+validation]),
                       expected, atol=1e-12, rtol=0):
        raise RuntimeError("Reload changed predictions")
    print("Frozen",digest,flush=True)
    forbidden = used.copy()
    tests["paired"] = pairs(read("pair_test"), "test", scenarios, used), {}
    independent = []
    for key in sorted(info):
        if key.startswith("rb_"):
            for row in read(key):
                label = {"ALLOW":0,"BLOCK":1,"ALERT":1}[row["expected_action"]]
                independent.append((row["prompt"], label, key))
    rows, removed = clean(independent, set())
    retained = [r for r in rows if group(r[0]) not in forbidden]
    tests["raucle"] = retained, dict(removed, group_overlap=len(rows)-len(retained))
    ref = json.loads((ROOT/"dashboard/attention.json").read_text())
    if checksum(ROOT/"attention.npz") != ref["weights_sha256"]:
        raise ValueError("Unexpected transformer")
    with np.load(ROOT/"attention.npz",allow_pickle=False) as raw:
        transformer = dict(raw)
    previous = load()
    report = dict(sha256=digest, sources=sources, fit=summary(parts[0]),
                  calibration_n=len(parts[1]), selection_n=len(parts[2])+len(validation),
                  selection=selection, tests={})
    for name,(rows,removed) in tests.items():
        if not rows:
            raise ValueError("Empty evaluation")
        result = compare(rows,model,transformer,ref["threshold"])
        result["methods"]["previous"] = metrics([r[1] for r in rows],
            probabilities(previous,[r[0] for r in rows]) >= previous[-1])
        report["tests"][name] = dict(result,removed=removed)
        print(name, [(k,v["tp"],v["fp"]) for k,v in result["methods"].items()
                     if k in ("previous","calibrated","gateway")],flush=True)
    report["review"] = review(report["tests"])
    (output/"paired.json").write_text(json.dumps(report,indent=2,allow_nan=False))


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("--data", type=Path, required=True)
    cli.add_argument("--output", type=Path, required=True)
    cli.add_argument("--fetch", action="store_true")
    args = cli.parse_args()
    run(args.data, args.output, args.fetch)
