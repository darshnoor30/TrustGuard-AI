"""Private test process for browser_test.cjs. Disposable SQLite and no network."""

import json, tempfile, sys, base64
from pathlib import Path
from isolated_tests import configure
from fastapi.testclient import TestClient
from service import Store, create_app

configure()
with tempfile.TemporaryDirectory() as d:
    import os

    db = str(Path(d) / "browser.db")
    if os.getenv("TG_SIGNED_TEST"):
        from test_identity import SignedTests

        SignedTests.setUpClass()
        fixture = SignedTests()
        store = Store(db, tenant="lab", issuer=fixture.profile())
        keys = {"reviewer": fixture.make("tom")}
    else:
        store = Store(db)
        keys = {r: store.issue("lab-" + r, r, 300) for r in ("agent", "reviewer")}
    with TestClient(create_app(store)) as client:
        print(
            json.dumps(keys),
            flush=True,
        )
        for line in sys.stdin:
            req = json.loads(line)
            r = client.request(
                req["method"],
                req["path"],
                headers=req["headers"],
                content=req.get("body"),
            )
            print(
                json.dumps(
                    dict(
                        status=r.status_code,
                        headers=dict(r.headers),
                        body=base64.b64encode(r.content).decode(),
                    )
                ),
                flush=True,
            )
