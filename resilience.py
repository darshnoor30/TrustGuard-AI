"""Destructive fault injection is confined to the child running a new temporary lab."""

import json, os, sys, subprocess, tempfile, time
from contextlib import contextmanager
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch
from http.client import RemoteDisconnected
from lab_identity import provision, mint
from network_check import require, client, serve
from service import configured_store, create_app
from recovery import backup, restore


def child():
    if os.environ.get("TG_DRILL_PARENT") != str(os.getppid()) or os.environ.get(
        "TRUSTGUARD_DSN_FILE"
    ):
        raise SystemExit("Use the isolated drill entry point")
    store = configured_store()
    original = store.record

    def interrupted(conn, actor, tool, decision, reason, **kw):
        if (
            tool == "create_ticket"
            and decision == "ALLOW"
            and kw.get("category") == "maintenance"
        ):
            if (
                conn.in_transaction
                and conn.execute("SELECT COUNT(*) FROM tickets").fetchone()[0] == 1
                and conn.execute("SELECT COUNT(*) FROM results").fetchone()[0] == 1
            ):
                os._exit(73)
            raise RuntimeError("Fault point missed")
        return original(conn, actor, tool, decision, reason, **kw)

    if sys.argv[-1] == "fault":
        store.record = interrupted
    with serve(create_app(store)) as port:
        print(port, flush=True)
        sys.stdin.readline()


@contextmanager
def worker(mode="normal"):
    with subprocess.Popen(
        [sys.executable, "-u", __file__, "--private-worker", mode],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
    ) as proc:
        try:
            port = int(proc.stdout.readline())
            call = client(port)
            require(call("/ready")["ready"], "Worker not ready")
            yield proc, call
        finally:
            if proc.poll() is None:
                proc.stdin.close()
                try:
                    proc.wait(timeout=12)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()


def drill():
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp) / "lab"
        provision(root)
        env = dict(
            TG_DRILL_PARENT=str(os.getpid()),
            TRUSTGUARD_DB=str(root / "db.sqlite"),
            TRUSTGUARD_TENANT="lab",
            TRUSTGUARD_KEY_FILE=str(root / "ledger.key"),
            TRUSTGUARD_ISSUER_FILE=str(root / "identity/issuer.json"),
            TRUSTGUARD_DSN_FILE="",
            TRUSTGUARD_PLANNER="local",
            TRUSTGUARD_ENGINE="native",
        )
        with patch.dict(os.environ, env):

            def login(call, role):
                return call("/sessions", mint(root, role), {})["token"]

            with worker("fault") as (proc, first), worker() as (_, second):
                a = login(first, "agent")
                r = login(second, "reviewer")
                req = {"tool": "create_ticket", "args": {"category": "maintenance"}}
                aid = first("/actions", a, req)["approval_id"]
                payload = dict(approval_id=aid)
                try:
                    first("/approvals", r, payload)
                except (
                    RemoteDisconnected,
                    ConnectionResetError,
                    ConnectionAbortedError,
                ):
                    pass
                require(
                    proc.wait(timeout=8) == 73,
                    "Did not reach the precommit failure point",
                )
                require(not second("/tickets", r), "Partial write")
                require(
                    second("/pending", r)[0]["id"] == aid, "Pending approval was lost"
                )
                require(
                    second("/audit", r)["chain_valid"],
                    "Ledger invalid after process exit",
                )
                require(
                    second("/approvals", r, payload)["decision"] == "ALLOW",
                    "Retry failed",
                )
                require(
                    second("/approvals", r, payload)["decision"] == "BLOCK",
                    "Duplicate retry allowed",
                )
                with worker() as (_, third):
                    req["args"]["category"] = "support"
                    for _ in range(10):
                        aid = third("/actions", a, req)["approval_id"]
                        with ThreadPoolExecutor(2) as pool:
                            outcomes = list(
                                pool.map(
                                    lambda call: call(
                                        "/approvals", r, {"approval_id": aid}
                                    )["decision"],
                                    [second, third],
                                )
                            )
                        require(
                            sorted(outcomes) == ["ALLOW", "BLOCK"],
                            "Duplicate cross-process approval",
                        )
                    require(len(third("/tickets", r)) == 11, "Persisted total mismatch")
                    third("/actions", a, req)
                    directory = root / "snapshot"
                    tag = backup(configured_store(), directory)
                    old = mint(root, "reviewer")
            restored = restore(directory, root / "clean", tag)
            require(restored["closed"] == 1, "Pending request survived recovery")
            os.environ["TRUSTGUARD_DB"] = restored["database"]
            with worker() as (_, call):
                call("/sessions", old, {}, 403)
                call("/audit", r, status=403)
                if time.time() < restored["cutoff"] + 1:
                    time.sleep(restored["cutoff"] + 1.05 - time.time())
                fresh = login(call, "reviewer")
                require(
                    len(call("/tickets", fresh)) == 11 and not call("/pending", fresh),
                    "Restored counts",
                )
                require(call("/audit", fresh)["chain_valid"], "Restored ledger")
            return dict(
                storage="sqlite",
                transport="HTTP across child processes",
                fault_exit=73,
                partial_tickets=0,
                retry_commits=1,
                duplicate_retry_blocked=True,
                races=10,
                concurrent_votes=20,
                restored_tickets=11,
                old_grant_rejected=True,
                pre_restore_token_rejected=True,
                invalidated_pending=restored["closed"],
                ledger_valid=True,
            )


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--private-worker":
        child()
    else:
        print(json.dumps(drill(), indent=2))
