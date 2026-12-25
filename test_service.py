import tempfile, unittest
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from service import Store, create_app
from fastapi.testclient import TestClient


class PersistentTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = str(Path(self.tmp.name) / "test.db")
        self.now = 100
        self.s = Store(self.path, lambda: self.now)
        self.a = self.s.issue("agent", "agent")
        self.r = self.s.issue("reviewer", "reviewer")

    def tearDown(self):
        self.tmp.cleanup()

    def pending(self):
        return self.s.request(self.a, "create_ticket", {"category": "support"})[
            "approval_id"
        ]

    def test_restart(self):
        p = self.pending()
        s = Store(self.path, lambda: self.now)
        self.assertEqual(s.approve(self.r, p)["decision"], "ALLOW")
        self.assertTrue(s.audit(self.r)["chain_valid"])

    def test_concurrent_replay(self):
        p = self.pending()
        with ThreadPoolExecutor(4) as e:
            results = list(
                e.map(lambda _: self.s.approve(self.r, p)["decision"], range(8))
            )
        self.assertEqual(results.count("ALLOW"), 1)

    def test_revocation(self):
        p = self.pending()
        self.s.revoke(self.a)
        self.assertEqual(self.s.approve(self.r, p)["decision"], "BLOCK")

    def test_expiry(self):
        p = self.pending()
        self.now += 61
        self.assertEqual(self.s.approve(self.r, p)["decision"], "BLOCK")

    def test_self_approval(self):
        self.assertEqual(
            self.s.approve(self.s.issue("agent", "reviewer"), self.pending())[
                "decision"
            ],
            "BLOCK",
        )

    def test_default_deny(self):
        self.assertEqual(
            self.s.request(self.a, "read_document", {"id": "private"})["decision"],
            "BLOCK",
        )

    def test_http(self):
        client = TestClient(create_app(self.s))
        self.assertEqual(client.get("/audit").status_code, 401)
        self.assertEqual(
            client.get(
                "/audit", headers={"Authorization": "Bearer " + self.a}
            ).status_code,
            403,
        )
        self.assertEqual(
            client.post(
                "/actions",
                headers={"Authorization": "Bearer " + self.a},
                json={"tool": "read_document", "args": {"id": "public-guide"}},
            ).json()["decision"],
            "ALLOW",
        )

    def test_tamper(self):
        self.pending()
        with self.s.tx() as c:
            c.execute("UPDATE audit SET digest='bad'")
        self.assertFalse(self.s.audit(self.r)["chain_valid"])
