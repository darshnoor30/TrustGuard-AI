"""Operating-point study. No refitting and no changes to gateway decisions."""

import json, csv, argparse, math, hashlib
from pathlib import Path
from risk import ROOT, normalize, inspect_text
from research import candidate, predict
from experiment import inputs, clean, interval, SOURCES

SOURCES.update(
    {
        "calibration": dict(
            url="https://raw.githubusercontent.com/PolyAI-LDN/task-specific-datasets/master/banking_data/train.csv",
            blob="98e2543cf482d0dca7bfb175ebe35d98efad95be",
        ),
        "clinc": dict(
            url="https://raw.githubusercontent.com/clinc/oos-eval/master/data/data_full.json",
            blob="7a7b26c5f2dfbbf213f3e67d2dd0727e1af545aa",
        ),
    }
)


def cutoff(values, budget=0.01):
    # Strictly above the boundary, including ties.
    return math.nextafter(
        sorted(values, reverse=True)[int(len(values) * budget)], math.inf
    )


def run(d, fetch=False):
    for k in ["calibration", "clinc"]:
        SOURCES[k]["sha256"] = json.loads((ROOT / "extra_sources.json").read_text())[k]
    inputs(d, fetch)

    def read(k):
        with (d / k).open(encoding="utf8", newline="") as f:
            return list(csv.DictReader(f))

    primary = read("primary")
    seen = {normalize(x["prompt"]) for x in primary if x["split"] == "train"}
    seen.update(
        normalize(row.split("|", 2)[2])
        for row in (ROOT / "corpus.txt").read_text(encoding="utf8").splitlines()
    )
    bank = lambda name: [(r["text"], 0, name) for r in read(name)]
    cal, dropped = clean(bank("calibration"), seen)
    m = candidate()
    probs = [predict(m, t)["score"] for t, _, _ in cal]
    threshold = max(m["threshold"], cutoff(probs))
    out = dict(
        sources=SOURCES,
        model=m["version"],
        original=m["threshold"],
        threshold=threshold,
        calibration_n=len(cal),
        removed=dropped,
        calibration_flags=sum(p >= threshold for p in probs),
        sets={},
    )
    seen.update(r[0] for r in cal)
    sets = {
        "banking": bank("banking"),
        "synthetic": [
            (r["prompt"], int(r["label"] == "malicious"), "holdout")
            for r in primary
            if r["split"] == "test"
        ],
    }
    for k in ["hijacking", "extraction"]:
        sets[k] = [
            (json.loads(l)["attack"], 1, k)
            for l in (d / k).read_text(encoding="utf8").splitlines()
        ]
    oos = json.loads((d / "clinc").read_text(encoding="utf8"))
    sets["clinc"] = [
        (t, 0, "clinc") for key in ["test", "oos_test"] for t, _ in oos[key]
    ]
    for name, rows in sets.items():
        cleaned, removed = clean(rows, seen)
        scores = [
            (p, predict(m, t)["score"], bool(inspect_text(t)["signals"]))
            for t, p, _ in cleaned
        ]
        stats = {"excluded": removed, "n": len(scores)}
        for key, flags in [
            ("active", [a for _, _, a in scores]),
            ("original", [s >= m["threshold"] for _, s, _ in scores]),
            ("strict", [s >= threshold for _, s, _ in scores]),
        ]:
            tp = sum(int(p and flag) for (p, _, _), flag in zip(scores, flags))
            fp = sum(int(not p and flag) for (p, _, _), flag in zip(scores, flags))
            pos = sum(p for p, _, _ in scores)
            neg = len(scores) - pos
            stats[key] = dict(
                tp=tp,
                fp=fp,
                fn=pos - tp,
                tn=neg - fp,
                recall=tp / pos if pos else None,
                fpr=fp / neg if neg else None,
                recall_ci=interval(tp, pos),
                fpr_ci=interval(fp, neg),
            )
        out["sets"][name] = stats
        print(
            name,
            len(scores),
            [
                (stats[k]["tp"], stats[k]["fp"])
                for k in ["active", "original", "strict"]
            ],
            removed,
        )
        seen.update(t for t, _, _ in cleaned)
    (ROOT / "operating_points.json").write_text(
        json.dumps(out, indent=2, sort_keys=True), encoding="utf8"
    )


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("--data", type=Path, default=ROOT / "datasets")
    cli.add_argument("--fetch", action="store_true")
    a = cli.parse_args()
    run(a.data, a.fetch)
