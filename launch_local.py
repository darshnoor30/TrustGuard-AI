"""Windows-friendly launch and verification. Never change configured storage or planner."""

import argparse
import os
import socket
import subprocess
import sys
import threading
import webbrowser
from network_check import client, serve, require
from service import configured_store, create_app


def probe(port):
    call = client(port)
    require(call("/ready")["ready"] is True, "Gateway unavailable")
    print("Independent HTTP client passed", flush=True)


def launch(check=False):
    from contextlib import ExitStack

    with ExitStack() as scope:
        if check:
            import tempfile
            from unittest.mock import patch
            from pathlib import Path
            from lab_identity import provision

            root = Path(scope.enter_context(tempfile.TemporaryDirectory())) / "demo"
            provision(root)
            scope.enter_context(
                patch.dict(
                    os.environ,
                    TRUSTGUARD_DB=str(root / "lab.db"),
                    TRUSTGUARD_KEY_FILE=str(root / "ledger.key"),
                    TRUSTGUARD_ISSUER_FILE="",
                    TRUSTGUARD_DSN_FILE="",
                    TRUSTGUARD_PLANNER="local",
                    TRUSTGUARD_ENGINE="native",
                    TRUSTGUARD_TENANT="lab",
                )
            )
            occupied = scope.enter_context(socket.socket())
            occupied.bind(("127.0.0.1", 0))
            occupied.listen()
            port = occupied.getsockname()[1]
        else:
            port = int(os.getenv("TRUSTGUARD_PORT", "8765"))
        store = configured_store()
        actual = scope.enter_context(serve(create_app(store), port, alternate=True))
        subprocess.run(
            [sys.executable, __file__, "--probe", str(actual)], check=True, timeout=45
        )
        if check:
            require(actual != port, "Port conflict")
            print("Occupied port recovery passed")
            return
        url = f"http://127.0.0.1:{actual}/"
        print("Gateway ready", url, flush=True)
        if not store.issuer:
            for role in ("agent", "reviewer"):
                print(
                    "Private demo token for",
                    role,
                    store.issue("demo-" + role, role, 3600),
                    flush=True,
                )
        print("Keep this window open. Press Ctrl+C to stop.", flush=True)
        try:
            webbrowser.open_new_tab(url)
            threading.Event().wait()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--probe", type=int)
    group.add_argument("--check", action="store_true")
    group.add_argument("--diagnose", action="store_true")
    group.add_argument("--postgres", action="store_true")
    group.add_argument("--full", action="store_true")
    args = parser.parse_args()
    if args.probe:
        probe(args.probe)
    elif args.diagnose or args.postgres or args.full:
        import host_check

        sys.exit(host_check.run(args.postgres or args.full, args.full))
    else:
        launch(args.check)
