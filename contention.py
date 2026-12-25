"""Reproducible concurrent approval workload with disposable storage."""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from tempfile import TemporaryDirectory
from pathlib import Path
from time import perf_counter
import json, math, platform, sqlite3
from fastapi.testclient import TestClient
from service import Store, create_app


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def run(workers, rounds=10, baseline=False):
    if not 1 <= workers <= 32 or not 1 <= rounds <= 30:
        raise ValueError("Expected 1–32 workers and 1–30 rounds")
    with TemporaryDirectory() as tmp:
        path = str(Path(tmp) / "race.db")
        s = Store(path)
        if baseline:
            # Harness only, always uses a disposable SQLite file.
            s.tx = s._sqlite_tx
        agent = s.issue("agent", "agent", 1800)
        reviewers = [s.issue(f"reviewer-{i}", "reviewer", 1800) for i in range(workers)]
        history = []
        elapsed = []
        with TestClient(create_app(s)) as client, ThreadPoolExecutor(workers) as pool:
            for scenario in ("approve", "reject", "mixed"):
                for _ in range(rounds):
                    pending = s.request(agent, "create_ticket", {"category": "support"})
                    aid = pending["approval_id"]
                    gate = Barrier(workers, timeout=20)

                    def attempt(i):
                        accept = scenario == "approve" or (
                            scenario == "mixed" and i % 2 == 0
                        )
                        gate.wait()
                        start = perf_counter()
                        response = client.post(
                            "/approvals",
                            headers={"Authorization": "Bearer " + reviewers[i]},
                            json={"approval_id": aid, "accept": accept},
                        )
                        ms = round((perf_counter() - start) * 1000, 3)
                        require(
                            response.status_code == 200, f"HTTP {response.status_code}"
                        )
                        data = response.json()
                        return dict(
                            index=i,
                            accept=accept,
                            decision=data["decision"],
                            reason=data["reason"],
                            ms=ms,
                        )

                    start = perf_counter()
                    outcomes = list(pool.map(attempt, range(workers)))
                    elapsed.append(perf_counter() - start)
                    winners = [o for o in outcomes if o["reason"] != "invalid approval"]
                    require(len(winners) == 1, "Expected one terminal decision")
                    win = winners[0]
                    require(
                        (win["decision"], win["reason"])
                        == (
                            ("ALLOW", "approved exact stored action")
                            if win["accept"]
                            else ("BLOCK", "reviewer rejected")
                        ),
                        "Terminal decision mismatched input",
                    )
                    require(
                        all(o is win or o["decision"] == "BLOCK" for o in outcomes),
                        "Losing review allowed",
                    )
                    history.append(
                        dict(
                            scenario=scenario,
                            created=win["accept"],
                            reference=s.digest(aid)[:16],
                            attempts=outcomes,
                        )
                    )
        reopened = Store(path)
        ledger = reopened.audit(reviewers[0])
        require(ledger["chain_valid"], "Invalid ledger after restart")
        require(
            len(ledger["events"]) == len(history) * (workers + 1),
            "Missing audit events",
        )
        expected = {h["reference"] for h in history if h["created"]}
        with reopened.tx() as db:
            require(
                db.execute("SELECT COUNT(*) FROM tickets").fetchone()[0]
                == len(expected),
                "Ticket count mismatch",
            )
            require(
                {row[0] for row in db.execute("SELECT reference FROM results")}
                == expected,
                "Receipt mismatch",
            )
            require(
                db.execute("SELECT COUNT(*) FROM approvals WHERE used=0").fetchone()[0]
                == 0,
                "Pending approval after review",
            )
        samples = sorted(o["ms"] for h in history for o in h["attempts"])

        def quantile(p):
            return samples[math.ceil(len(samples) * p) - 1]

        return dict(
            workers=workers,
            requests=len(samples),
            races=len(history),
            tickets=len(expected),
            replays_blocked=len(samples) - len(history),
            events=len(ledger["events"]),
            p50_ms=quantile(0.5),
            p95_ms=quantile(0.95),
            max_ms=max(samples),
            review_rps=round(len(samples) / sum(elapsed), 2),
            history=history,
        )


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--baseline", action="store_true", help="Use Phase 8 transaction scheduling"
    )
    args = parser.parse_args()
    from isolated_tests import configure

    configure()
    print(
        json.dumps(
            dict(
                python=platform.python_version(),
                sqlite=sqlite3.sqlite_version,
                platform=platform.system(),
                runs=[run(n, baseline=args.baseline) for n in [1, 4, 8, 16]],
            ),
            indent=2,
        )
    )
