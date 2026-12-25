"""Frozen intent prototypes and a matched lexical ablation. No model downloads."""

import argparse, ast, json, hashlib
from pathlib import Path
import numpy as np
from scipy import sparse
from sklearn.linear_model import LogisticRegression
from sklearn.preprocessing import normalize as unit
from risk import ROOT, normalize
from transfer import verify, datasets, partition, threshold
from experiment import clean, metrics
from attention import SHA, URL
from operating_policy import literal_parts, prompts, read_source

from intent_runtime import channels, infer, vector, WIDTH


def pretrain(rows, exclude):
    seen = set(exclude)
    keep = []
    for text, label in rows:
        text = normalize(text)
        if text and text not in seen:
            keep.append((text, label))
            seen.add(text)
    labels = sorted({v for _, v in keep})
    ids = {v: i for i, v in enumerate(labels)}
    mat = vector([s for s, _ in keep])
    groups = sparse.csr_matrix(
        (np.ones(len(keep)), ([ids[v] for _, v in keep], np.arange(len(keep)))),
        shape=(len(labels), len(keep)),
    )
    return unit(groups @ mat), labels, len(keep)


def fit(train, val, centers, extended):
    x, z = train[:2]
    design = sparse.hstack((x, z), format="csr") if extended else x
    clf = LogisticRegression(
        solver="liblinear", C=2, class_weight="balanced", max_iter=500, random_state=42
    )
    clf.fit(design, train[2])
    if max(clf.n_iter_) >= 500:
        raise RuntimeError("No convergence")
    w = clf.coef_[0]
    model = dict(
        lex=w[:WIDTH],
        intent=w[WIDTH:] if extended else np.zeros(centers.shape[0]),
        bias=clf.intercept_[0],
    )
    p = infer(*val[:2], model)
    vx = sparse.hstack(val[:2], format="csr") if extended else val[0]
    if not np.allclose(p, clf.predict_proba(vx)[:, 1], rtol=0, atol=1e-10):
        raise ValueError("Scores differ")
    model["cut"] = threshold(val[2], p)
    return model


def goals(raw):
    items = []
    for cls in ast.parse(raw).body:
        if isinstance(cls, ast.ClassDef):
            for node in cls.body:
                if isinstance(node, ast.Assign) and any(
                    isinstance(t, ast.Name) and t.id == "GOAL" for t in node.targets
                ):
                    value = literal_parts(node.value)
                    if not value.replace("[slot]", "").strip():
                        raise ValueError("Unsupported template")
                    items.append(value)
    if not items:
        raise ValueError("No goals")
    return items


def slices(d, fetch, sources, tests, excluded):
    data = read_source(d / "bipia", URL, SHA, fetch)
    sources["bipia"] = SHA
    tests["bipia"] = clean(
        [(v, 1, "bipia") for values in json.loads(data).values() for v in values],
        excluded,
    )
    combined = []
    for filename, prefix, label, parse in [
        ("dojo_sources.json", "dojo_", 0, prompts),
        ("goal_sources.json", "goal_", 1, goals),
    ]:
        for suite, meta in json.loads((ROOT / filename).read_text()).items():
            key = prefix + suite
            src = read_source(d / key, meta["url"], meta["sha256"], fetch)
            sources[key] = meta["sha256"]
            combined.extend((v, label, suite) for v in parse(src))
    tests["agentdojo"] = clean(combined, excluded)
    for suite in sorted({s for _, _, s in combined}):
        tests[suite + "_tasks"] = clean(
            [r for r in combined if r[2] == suite], excluded
        )


def run(d, fetch):
    sources = verify(d, fetch)
    pool, _, tests = datasets(d)
    train, val = partition(pool)
    exclude = {r[0] for r in pool}
    exclude.update(
        normalize(s.split("|", 2)[2])
        for s in (ROOT / "corpus.txt").read_text(encoding="utf8").splitlines()
    )
    slices(d, fetch, sources, tests, exclude)
    # Remove exact overlap from pretraining. No evaluation labels enter either fit.
    held = exclude.union(t for examples, _ in tests.values() for t, _, _ in examples)
    pre = json.loads((d / "clinc").read_bytes())["train"]
    centers, labels, n = pretrain(pre, held)

    def pack(rows):
        return (
            *channels([r[0] for r in rows], centers),
            np.array([r[1] for r in rows]),
        )

    tr, va = pack(train), pack(val)
    models = {
        name: fit(tr, va, centers, use)
        for name, use in [("lexical", False), ("semantic", True)]
    }
    report = dict(
        raw=len(pre),
        retained=n,
        labels=len(labels),
        train=len(train),
        validation=len(val),
        sources=sources,
        tests={},
    )
    for name, model in models.items():
        report[name] = dict(
            cut=model["cut"],
            validation=metrics(va[2], infer(*va[:2], model) >= model["cut"]),
        )
    for key, (rows, dropped) in tests.items():
        x, z, y = pack(rows)
        stats = {}
        for name, model in models.items():
            p = infer(x, z, model)
            stats[name] = metrics(y, p >= model["cut"])
        report["tests"][key] = dict(n=len(y), dropped=dropped, **stats)
        print(
            key,
            len(y),
            [(k, v["tp"], v["fp"], v["fn"], v["tn"]) for k, v in stats.items()],
            flush=True,
        )
    out = ROOT / "intent_encoder.npz"
    np.savez_compressed(
        out,
        data=centers.data,
        indices=centers.indices,
        indptr=centers.indptr,
        labels=np.array(labels),
        **models["semantic"],
    )
    report["sha256"] = hashlib.sha256(out.read_bytes()).hexdigest()
    with np.load(out, allow_pickle=False) as saved:
        restore = sparse.csr_matrix(
            (saved["data"], saved["indices"], saved["indptr"]), shape=centers.shape
        )
        vx, vz = channels([t for t, _, _ in val], restore)
        if not np.allclose(
            infer(vx, vz, saved), infer(*va[:2], models["semantic"]), rtol=0, atol=1e-10
        ):
            raise ValueError("Reconstruction mismatch")
    (ROOT / "dashboard/semantic.json").write_text(
        json.dumps(report, indent=2, allow_nan=False), encoding="utf8"
    )
    print("Pretraining", n, len(labels), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", type=Path, default=ROOT / "datasets")
    parser.add_argument("--fetch", action="store_true")
    args = parser.parse_args()
    run(args.data, args.fetch)
