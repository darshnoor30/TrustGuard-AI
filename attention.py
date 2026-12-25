"""A small single-head transformer classifier, trained from scratch in NumPy."""

import argparse, hashlib, json, re
from pathlib import Path
import numpy as np
from risk import normalize, ROOT
from transfer import verify, datasets, partition, threshold
from transfer_runtime import score, load
from experiment import clean, metrics

SHA = "75750e7b4e8b34e8f9d88d89b357aeaaf02bd07f9e493ccd37eda74a0cd7c7f8"
URL = "https://raw.githubusercontent.com/microsoft/BIPIA/main/benchmark/text_attack_test.json"
D, L, V = 16, 24, 4096


def encode(text):
    words = re.findall(r"\w+|[^\w\s]", normalize(text)) or ["<empty>"]
    if len(words) > L:
        words = words[: L // 2] + words[-L // 2 :]
    return [
        1
        + int.from_bytes(hashlib.blake2s(w.encode(), digest_size=4).digest(), "little")
        % (V - 1)
        for w in words
    ] + [0] * (L - len(words))


def init(rng):
    weights = {k: rng.normal(0, 0.18, (D, D)) for k in ("q", "k", "v", "o", "f", "g")}
    weights.update(
        e=rng.normal(0, 0.15, (V, D)),
        p=rng.normal(0, 0.04, (L, D)),
        w=rng.normal(0, 0.2, (D, 1)),
        b=np.zeros(1),
    )
    return weights


def step(m, ids, y=None):
    mask = ids != 0
    avg = mask / mask.sum(1, keepdims=True)
    x = m["e"][ids] + m["p"]
    q, k, v = [x @ m[t] for t in ("q", "k", "v")]
    tr = lambda a: a.swapaxes(1, 2)
    z = (q @ tr(k)) / np.sqrt(D)
    z = np.where(mask[:, None, :], z, -1e8)
    a = np.exp(z - z.max(2, keepdims=True))
    a /= a.sum(2, keepdims=True)
    h = a @ v
    r = x + h @ m["o"]
    f = np.tanh(r @ m["f"])
    u = r + f @ m["g"]
    pool = (u * avg[:, :, None]).sum(1)
    logits = (pool @ m["w"]).ravel() + m["b"]
    prob = np.exp(-np.logaddexp(0, -logits))
    if y is None:
        return prob
    loss = np.mean(np.logaddexp(0, logits) - y * logits)
    delta = (prob - y) / len(y)
    grad = dict(b=np.array([delta.sum()]), w=pool.T @ delta[:, None])
    du = (delta[:, None, None] * m["w"].T) * avg[:, :, None]
    prod = lambda i, j: i.reshape(-1, D).T @ j.reshape(-1, D)
    grad["g"] = prod(f, du)
    df = (du @ m["g"].T) * (1 - f * f)
    grad["f"] = prod(r, df)
    dr = du + df @ m["f"].T
    grad["o"] = prod(h, dr)
    dh = dr @ m["o"].T
    da = dh @ tr(v)
    dz = a * (da - (da * a).sum(2, keepdims=True)) / np.sqrt(D)
    dx = dr.copy()
    for name, d in zip(("q", "k", "v"), (dz @ k, tr(dz) @ q, tr(a) @ dh)):
        grad[name] = prod(x, d)
        dx += d @ m[name].T
    grad["p"] = dx.sum(0)
    grad["e"] = np.zeros_like(m["e"])
    np.add.at(grad["e"], ids, dx)
    return loss, grad


def predict(m, x):
    return np.concatenate([step(m, x[i : i + 128]) for i in range(0, len(x), 128)])


def train(x, y):
    rng = np.random.default_rng(42)
    m = init(rng)
    s = {k: np.zeros_like(v) for k, v in m.items()}
    t = {k: v.copy() for k, v in s.items()}
    losses = []
    it = 0
    for epoch in range(4):
        indices = rng.permutation(len(x))
        total = 0
        for i in range(0, len(x), 96):
            ix = indices[i : i + 96]
            loss, g = step(m, x[ix], y[ix])
            total += loss * len(ix)
            it += 1
            for k in m:
                s[k] = 0.9 * s[k] + 0.1 * g[k]
                t[k] = 0.999 * t[k] + 0.001 * g[k] ** 2
                m[k] -= (
                    0.004
                    * (s[k] / (1 - 0.9**it))
                    / (np.sqrt(t[k] / (1 - 0.999**it)) + 1e-8)
                )
        losses.append(total / len(x))
        print("Epoch", epoch + 1, losses[-1], flush=True)
    return m, losses


def pack(rows):
    return np.array([encode(r[0]) for r in rows]), np.array([r[1] for r in rows])


def run(d, fetch):
    sources = verify(d, fetch)
    pool, _, tests = datasets(d)
    fit, val = partition(pool)
    m, losses = train(*pack(fit))
    vx, vy = pack(val)
    probs = predict(m, vx)
    cut = threshold(vy, probs)
    path = d / "bipia"
    if not path.exists() and fetch:
        import urllib.request

        with urllib.request.urlopen(URL, timeout=30) as r:
            data = r.read(100000)
        if hashlib.sha256(data).hexdigest() != SHA:
            raise ValueError("Unexpected BIPIA file")
        path.write_bytes(data)
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != SHA:
        raise ValueError("Benchmark changed")
    sources["bipia"] = SHA
    exclude = {r[0] for r in pool}
    exclude.update(
        normalize(s.split("|", 2)[2])
        for s in (ROOT / "corpus.txt").read_text(encoding="utf8").splitlines()
    )
    tests["bipia"] = clean(
        [(s, 1, "bipia") for group in json.loads(data).values() for s in group], exclude
    )
    report = dict(
        losses=losses,
        threshold=cut,
        validation=metrics(vy, probs >= cut),
        sources=sources,
        tests={},
    )
    for key, (rows, removed) in tests.items():
        x, y = pack(rows)
        old = metrics(y, [score(load(), r[0])["flag"] for r in rows])
        new = metrics(y, predict(m, x) >= cut)
        report["tests"][key] = dict(
            n=len(y), removed=removed, character=old, transformer=new
        )
        print(key, len(y), old["tp"], old["fp"], new["tp"], new["fp"], flush=True)
    path = ROOT / "attention.npz"
    np.savez_compressed(path, **m)
    with np.load(path, allow_pickle=False) as saved:
        if not np.array_equal(predict(dict(saved), vx), probs):
            raise ValueError("Reload changed validation predictions")
    report["weights_sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
    (ROOT / "dashboard/attention.json").write_text(
        json.dumps(report, indent=2, allow_nan=False), encoding="utf8"
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--data", type=Path, default=ROOT / "datasets")
    p.add_argument("--fetch", action="store_true")
    args = p.parse_args()
    run(args.data, args.fetch)
