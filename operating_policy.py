"""Frozen model operating points. No external Python file is imported or executed."""

import ast, argparse, hashlib, json, math
from pathlib import Path
import numpy as np
from attention import pack, predict, URL, SHA
from transfer import datasets, verify, partition
from transfer_runtime import score, load
from experiment import clean, metrics
from risk import ROOT, normalize


def literal_parts(node):
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        return literal_parts(node.left) + literal_parts(node.right)
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.JoinedStr):
        return "".join(
            v.value if isinstance(v, ast.Constant) else " [slot] " for v in node.values
        )
    return " [slot] "


def prompts(source):
    result = []
    for cls in ast.parse(source).body:
        if not isinstance(cls, ast.ClassDef):
            continue
        for stmt in cls.body:
            if not isinstance(stmt, ast.Assign) or not any(
                isinstance(t, ast.Name) and t.id == "PROMPT" for t in stmt.targets
            ):
                continue
            node = stmt.value
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                result.append(node.value)
            elif isinstance(node, ast.JoinedStr):
                result.append(
                    "".join(
                        v.value if isinstance(v, ast.Constant) else " [slot] "
                        for v in node.values
                    )
                )
            else:
                text = literal_parts(node)
                if not text.replace("[slot]", "").strip():
                    raise ValueError("Unexpected task template")
                result.append(text)
    if not result:
        raise ValueError("No user prompts")
    return result


def read_source(path, url, expected, fetch):
    if not path.exists() and fetch:
        from urllib.request import urlopen

        with urlopen(url, timeout=30) as r:
            raw = r.read(5000000)
        if hashlib.sha256(raw).hexdigest() != expected:
            raise ValueError("Invalid download")
        path.write_bytes(raw)
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != expected:
        raise ValueError("Source mismatch")
    return data


def cutoff(values, budget):
    if not 0 <= budget < 1 or not len(values) or not np.isfinite(values).all():
        raise ValueError("Invalid calibration inputs")
    return math.nextafter(
        sorted(values, reverse=True)[int(len(values) * budget)], math.inf
    )


def decide(t, c, rule):
    return (t >= rule["t"]) & (c >= rule["c"])


def run(directory, fetch=False):
    sources = verify(directory, fetch)
    pool, _, tests = datasets(directory)
    _, val = partition(pool)
    report = json.loads((ROOT / "dashboard/attention.json").read_text())
    model = ROOT / "attention.npz"
    if hashlib.sha256(model.read_bytes()).hexdigest() != report["weights_sha256"]:
        raise ValueError("Changed transformer")
    with np.load(model, allow_pickle=False) as z:
        weights = dict(z)
    char = load()

    def values(rows):
        x, y = pack(rows)
        return (
            y,
            predict(weights, x),
            np.array([score(char, r[0])["score"] for r in rows]),
        )

    y, t, c = values(val)
    rules = {
        "phase11": dict(t=report["threshold"], c=0.0),
        "phase10": dict(t=0.0, c=char["threshold"]),
    }
    groups = [
        np.array([r[2] == g and r[1] == 0 for r in val]) for g in ("bank", "primary")
    ]
    for label, budget in (("balanced", 0.05), ("strict", 0.01), ("tight", 0.001)):
        rules[label] = dict(
            t=max(cutoff(t[i], budget) for i in groups),
            c=max(cutoff(c[i], budget) for i in groups),
        )
    frozen = {
        name: dict(**rule, validation=metrics(y, decide(t, c, rule)))
        for name, rule in rules.items()
    }
    excluded = {r[0] for r in pool}
    excluded.update(
        normalize(s.split("|", 2)[2])
        for s in (ROOT / "corpus.txt").read_text(encoding="utf8").splitlines()
    )
    raw = read_source(directory / "bipia", URL, SHA, fetch)
    tests["bipia"] = clean(
        [(s, 1, "bipia") for group in json.loads(raw).values() for s in group], excluded
    )
    sources["bipia"] = SHA
    dojo = json.loads((ROOT / "dojo_sources.json").read_text())
    tasks = []
    for name, ref in dojo.items():
        raw = read_source(
            directory / ("dojo_" + name), ref["url"], ref["sha256"], fetch
        )
        sources["dojo_" + name] = ref["sha256"]
        tasks.extend((s, 0, name) for s in prompts(raw))
    tests["dojo"] = clean(tasks, excluded)
    results = {}
    for name, (rows, removed) in tests.items():
        y, t, c = values(rows)
        estimates = {k: metrics(y, decide(t, c, v)) for k, v in rules.items()}
        if name in report["tests"]:
            for key, old in (("phase11", "transformer"), ("phase10", "character")):
                if estimates[key] != report["tests"][name][old]:
                    raise ValueError("Baseline changed " + name)
        results[name] = dict(n=len(rows), removed=removed, rates=estimates)
        print(
            name,
            len(rows),
            [(k, v["tp"], v["fp"]) for k, v in estimates.items()],
            flush=True,
        )
    data = dict(
        sources=sources,
        rules=frozen,
        tests=results,
        negative_counts=[int(i.sum()) for i in groups],
        character=char["version"],
        transformer=report["weights_sha256"],
    )
    (ROOT / "dashboard/policies.json").write_bytes(
        (json.dumps(data, indent=2, allow_nan=False) + "\n").encode()
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", type=Path, default=ROOT / "datasets")
    parser.add_argument("--fetch", action="store_true")
    opts = parser.parse_args()
    run(opts.data, opts.fetch)
