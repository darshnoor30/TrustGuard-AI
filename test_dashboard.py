import tempfile, unittest
from pathlib import Path
from fastapi.testclient import TestClient
from service import Store, create_app


class DashboardTests(unittest.TestCase):
    def test_assets(self):
        with tempfile.TemporaryDirectory() as d:
            client = TestClient(create_app(Store(str(Path(d) / "lab.db"))))
            response = client.get("/")
            self.assertEqual(response.status_code, 200)
            self.assertIn("TrustGuard AI", response.text)
            self.assertIn(
                "default-src 'self'", response.headers["content-security-policy"]
            )
            for asset in ("app.js", "style.css"):
                self.assertEqual(
                    client.get("/dashboard-assets/" + asset).status_code, 200
                )

    def test_dashboard_api_sequence(self):
        with tempfile.TemporaryDirectory() as d:
            store = Store(str(Path(d) / "lab.db"))
            client = TestClient(create_app(store))
            a = {"Authorization": "Bearer " + store.issue("agent", "agent")}
            r = {"Authorization": "Bearer " + store.issue("reviewer", "reviewer")}

            def action(tool, args):
                return client.post(
                    "/actions", headers=a, json={"tool": tool, "args": args}
                ).json()

            self.assertEqual(
                action("read_document", {"id": "public-guide"})["decision"], "ALLOW"
            )
            self.assertEqual(
                action("read_document", {"id": "private"})["decision"], "BLOCK"
            )
            p = action("create_ticket", {"category": "support"})
            self.assertEqual(p["decision"], "REQUIRE_APPROVAL")
            for decision in ("ALLOW", "BLOCK"):
                self.assertEqual(
                    client.post(
                        "/approvals", headers=r, json={"approval_id": p["approval_id"]}
                    ).json()["decision"],
                    decision,
                )
            ledger = client.get("/audit", headers=r).json()
            self.assertTrue(ledger["chain_valid"])
            self.assertEqual(len(ledger["events"]), 5)
