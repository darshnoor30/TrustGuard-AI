"""Local approval latency vs ledger size. No network or model calls in timed section."""

from pathlib import Path
import json, statistics, tempfile, time, math, platform
from service import Store


def run():
    results = []
    for size in (0, 1000, 10000):
        with tempfile.TemporaryDirectory() as d:
            s = Store(str(Path(d) / "load.db"))
            a = s.issue("agent", "agent", 3600)
            r = s.issue("review", "reviewer", 3600)
            with s.tx() as c:
                for _ in range(size):
                    s.record(c, "load", "read_document", "ALLOW", "synthetic history")
            ms = []
            for _ in range(20):
                p = s.request(a, "create_ticket", {"category": "support"})
                start = time.perf_counter_ns()
                out = s.approve(r, p["approval_id"])
                ms.append((time.perf_counter_ns() - start) / 1e6)
                if out["decision"] != "ALLOW":
                    raise RuntimeError("unexpected result")
            if len(s.tickets(r)) != 20 or not s.audit(r)["chain_valid"]:
                raise RuntimeError("integrity failure")
            results.append(
                dict(
                    initial_events=size,
                    approvals=len(ms),
                    median_ms=round(statistics.median(ms), 2),
                    p95_ms=round(sorted(ms)[math.ceil(0.95 * len(ms)) - 1], 2),
                    samples_ms=ms,
                )
            )
    print(
        json.dumps(
            dict(
                platform=platform.system(),
                python=platform.python_version(),
                results=results,
            ),
            indent=2,
        )
    )


if __name__ == "__main__":
    run()
