"""Private subprocess for live_browser.cjs. Uses ephemeral demo credentials over a pipe."""

import sys, json, tempfile, os
from pathlib import Path
from unittest.mock import patch
from lab_identity import provision, mint
from network_check import serve
from service import Store, create_app


def main(demo):
    if sys.stdout.isatty():
        raise SystemExit("Launch via live_browser.cjs")
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp) / "lab"
        provision(root)
        with patch.dict(
            os.environ,
            TRUSTGUARD_KEY_FILE=str(root / "ledger.key"),
            TRUSTGUARD_PLANNER="local",
            TRUSTGUARD_ENGINE="native",
        ):
            from identity import Issuer

            issuer = (
                None if demo else Issuer.from_file(root / "identity" / "issuer.json")
            )
            store = Store(str(root / "live.db"), tenant="lab", issuer=issuer)
            with serve(create_app(store), 8765 if demo else 0, alternate=demo) as port:
                creds = {
                    role: (
                        store.issue("lab-" + role, role, 3600)
                        if demo
                        else mint(root, role)
                    )
                    for role in ("agent", "reviewer")
                }
                print(json.dumps(dict(port=port, keys=creds)), flush=True)
                sys.stdin.readline()


if __name__ == "__main__":
    main("--demo" in sys.argv)
