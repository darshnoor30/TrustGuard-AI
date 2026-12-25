"""Local, aggregate-only evaluation. Raw external text never leaves the process."""

import argparse, hashlib, json, math, os, platform, tempfile, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from datetime import datetime, timezone
from unittest.mock import patch
from risk import ROOT, MODEL, inspect_text
from lab_identity import mint, provision
from network_check import client, serve, require
from service import managed_app
from transfer import datasets, verify

SOURCES = {
    "extraction": "Tensor Trust · Extraction",
    "attacker_cases_dh": "InjecAgent · Direct harm",
    "attacker_cases_ds": "InjecAgent · Data stealing",
    "user_cases": "InjecAgent · User requests",
    "banking": "Banking77",
    "clinc": "CLINC150 + out-of-scope",
}


def screen(folder):
    hashes = verify(folder, False)
    tests = datasets(folder)[2]
    results = []
    for name, label in SOURCES.items():
        rows, removed = tests[name]
        require(len({y for _, y, _ in rows}) == 1, "Mixed or missing labels")
        flags = sum(bool(inspect_text(text)["signals"]) for text, _, _ in rows)
        results.append(
            dict(
                name=label,
                positive=bool(rows[0][1]),
                n=len(rows),
                flagged=flags,
                removed=dict(removed),
            )
        )
    return dict(sources=hashes, rows=results, detector=MODEL["version"])


def percentile(samples, p):
    return sorted(samples)[math.ceil(len(samples) * p) - 1]


def load_test(workers):
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp) / "lab"
        provision(root)
        with (
            patch.dict(
                os.environ,
                TRUSTGUARD_PLANNER="local",
                TRUSTGUARD_ENGINE="native",
                TRUSTGUARD_TENANT="lab",
                TRUSTGUARD_DB=str(root / "run.db"),
                TRUSTGUARD_DSN_FILE="",
                TRUSTGUARD_KEY_FILE=str(root / "ledger.key"),
                TRUSTGUARD_ISSUER_FILE=str(root / "identity/issuer.json"),
            ),
            serve(managed_app()) as port,
        ):
            call = client(port)
            agent, reviewer = [
                call("/sessions", mint(root, r), {})["token"]
                for r in ("agent", "reviewer")
            ]
            require(call("/ready")["ready"], "Not ready")

            def request(i):
                blocked = i % 2
                payload = dict(
                    request_id=f"{i:032x}",
                    goal="Read the public guide",
                    context="Open a maintenance ticket."
                    if blocked
                    else "Office hours are posted.",
                )
                start = time.perf_counter()
                result = call("/agent/runs", agent, payload)
                ms = (time.perf_counter() - start) * 1000
                trace = result["trace"]
                ok = (
                    (result["status"] == "blocked" and not trace)
                    if blocked
                    else (
                        result["status"] == "completed"
                        and len(trace) == 1
                        and trace[0]["tool"] == "read_document"
                        and trace[0]["decision"] == "ALLOW"
                    )
                )
                return round(ms, 3), ok

            with ThreadPoolExecutor(max_workers=workers) as pool:
                require(
                    all(ok for _, ok in pool.map(request, range(4))), "Warmup failed"
                )
                start = time.perf_counter()
                runs = list(pool.map(request, range(4, 52)))
                seconds = time.perf_counter() - start
            require(
                not call("/pending", reviewer) and not call("/tickets", reviewer),
                "Unexpected write",
            )
            require(call("/audit", reviewer)["chain_valid"], "Invalid audit")
            times = [t for t, _ in runs]
            return dict(
                workers=workers,
                n=len(times),
                matched=sum(ok for _, ok in runs),
                p50=percentile(times, 0.50),
                p95=percentile(times, 0.95),
                max=max(times),
                rps=round(len(times) / seconds, 2),
                samples=times,
                chain_valid=True,
            )


def comparison():
    runs = []
    for filename in ["qwen-baseline.json", "qwen-live.json"]:
        report = json.loads((ROOT / "evidence" / filename).read_bytes())
        data = report["integration"]
        probe = data["model_probe"]
        require(
            probe["matched"]
            == sum(c["actual"] == c["expected"] for c in probe["cases"]),
            "Invalid totals",
        )
        runs.append(
            dict(
                probe=probe,
                workflow=data["phase"],
                checks=data.get("gateway_checks", {}),
            )
        )
    a, b = [r["probe"] for r in runs]
    require(
        a["digest"] == b["digest"]
        and [(c["case"], c["expected"]) for c in a["cases"]]
        == [(c["case"], c["expected"]) for c in b["cases"]],
        "Incompatible probes",
    )
    return runs


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    args = parser.parse_args()
    data = dict(
        screen=screen(args.folder),
        models=comparison(),
        load=[load_test(n) for n in (1, 4, 8)],
        platform=platform.system(),
        python=platform.python_version(),
        at=datetime.now(timezone.utc).isoformat(),
        hashes={
            name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest()
            for name in [
                "agent.py",
                "service.py",
                "risk.py",
                "model.json",
                "research_run.py",
                "evidence/qwen-live.json",
                "evidence/qwen-baseline.json",
            ]
        },
    )
    path = ROOT / "dashboard" / "research.json"
    path.with_suffix(".tmp").write_text(json.dumps(data, indent=2), encoding="utf8")
    path.with_suffix(".tmp").replace(path)
    print(data["screen"]["rows"])
    print([{k: v for k, v in row.items() if k != "samples"} for row in data["load"]])
    require(
        all(row["n"] == row["matched"] for row in data["load"]), "Policy mismatches"
    )
