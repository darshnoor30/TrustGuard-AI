"""Regression tests for the boundaries added in the portfolio release."""

import tempfile, unittest, json, sqlite3
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch
from fastapi.testclient import TestClient
from service import Store, create_app, QuotaExceeded
from integrity import verify_checkpoint


class Controls(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = str(Path(tmp.name) / "team.db")
        self.now = 150
        self.s = Store(self.path, lambda: self.now, tenant="blue")
        self.a = self.s.issue("agent", "agent")
        self.r = self.s.issue("review", "reviewer")
        self.u = self.s.issue("inspect", "auditor")
        self.c = TestClient(create_app(self.s))
        self.addCleanup(self.c.close)

    def pending(self):
        return self.s.request(self.a, "create_ticket", {"category": "maintenance"})[
            "approval_id"
        ]

    def read(self):
        return self.s.request(self.a, "read_document", {"id": "public-guide"})

    def test_modified_approval(self):
        aid = self.pending()
        with self.s.tx() as c:
            c.execute("UPDATE approvals SET category='support'")
        self.assertEqual(self.s.pending(self.r), [])
        self.assertEqual(self.s.approve(self.r, aid)["decision"], "BLOCK")
        self.assertEqual(self.s.tickets(self.u), [])

    def test_expiry_edit(self):
        aid = self.pending()
        with self.s.tx() as c:
            c.execute("UPDATE approvals SET expiry=expiry+3600")
        self.assertEqual(self.s.approve(self.r, aid)["decision"], "BLOCK")

    def test_key_binding(self):
        f = Path(self.path + ".key")
        if not f.exists():
            self.skipTest("external key configured")
        f.write_bytes(b"0" * 32)
        with self.assertRaises(ValueError):
            Store(self.path, tenant="blue")

    def test_tenant_binding(self):
        with self.assertRaises(ValueError):
            Store(self.path, tenant="other")
        other = Store(self.path + ".other", tenant="other")
        with self.assertRaises(PermissionError):
            other.audit(self.u)
        with self.assertRaises(PermissionError):
            other.request(self.a, "read_document", {})

    def test_reviewer_only(self):
        aid = self.pending()
        with self.assertRaises(PermissionError):
            self.s.approve(self.u, aid)
        with self.assertRaises(PermissionError):
            self.s.pending(self.u)
        with self.assertRaises(PermissionError):
            self.s.tickets(self.a)
        self.assertTrue(self.s.audit(self.u)["chain_valid"])

    def test_audit_must_validate_before_writing(self):
        aid = self.pending()
        with self.s.tx() as c:
            c.execute("UPDATE audit SET digest='changed'")
        self.assertEqual(self.s.approve(self.r, aid)["decision"], "BLOCK")
        self.assertFalse(self.s.tickets(self.u))
        self.assertIsNone(self.s.audit(self.u)["checkpoint"])

    def test_keyed_event(self):
        self.read()
        with self.s.tx() as c:
            b = json.loads(c.execute("SELECT body FROM audit").fetchone()[0])
            b["reason"] = "edited"
            raw = json.dumps(b, sort_keys=True)
            c.execute("UPDATE audit SET body=?,digest=?", (raw, self.s.digest(raw)))
        self.assertFalse(self.s.audit(self.u)["chain_valid"])

    def test_no_downgrade(self):
        self.read()
        with self.s.tx() as c:
            b = json.loads(c.execute("SELECT body FROM audit").fetchone()[0])
            b["policy"] = "v4"
            raw = json.dumps(b, sort_keys=True)
            c.execute("UPDATE audit SET body=?,digest=?", (raw, self.s.digest(raw)))
        self.assertFalse(self.s.audit(self.u)["chain_valid"])

    def test_receipt_detects_rollback(self):
        self.read()
        self.read()
        proof = self.s.audit(self.u)["checkpoint"]
        self.read()
        events = self.s.audit(self.u)["events"]
        verify = lambda e: verify_checkpoint(self.s.key, "blue", proof, e)
        self.assertTrue(verify(events))
        self.assertFalse(verify(events[:1]))
        events[-1]["reason"] = "changed"
        self.assertFalse(verify(events))
        self.assertFalse(verify_checkpoint(self.s.key, "red", proof, events))

    def test_reopened_race(self):
        aid = self.pending()
        stores = [Store(self.path, lambda: self.now, tenant="blue") for _ in range(4)]
        with ThreadPoolExecutor(4) as pool:
            results = list(
                pool.map(lambda s: s.approve(self.r, aid)["decision"], stores)
            )
        self.assertEqual(results.count("ALLOW"), 1)
        self.assertEqual(len(self.s.tickets(self.u)), 1)

    def test_rollback_after_fault(self):
        aid = self.pending()
        with patch.object(
            self.s, "record", side_effect=sqlite3.OperationalError("test failure")
        ):
            with self.assertRaises(sqlite3.OperationalError):
                self.s.approve(self.r, aid)
        self.assertEqual(self.s.tickets(self.u), [])
        self.assertEqual(self.s.approve(self.r, aid)["decision"], "ALLOW")

    def test_actor_budget(self):
        self.s.limit = 1
        self.read()
        second = self.s.issue("agent", "agent")
        again = Store(self.path, lambda: self.now, tenant="blue", limit=1)
        with self.assertRaises(QuotaExceeded):
            again.request(second, "read_document", {})
        self.now += 60
        self.assertEqual(self.read()["decision"], "ALLOW")

    def test_http_quota(self):
        self.s.limit = 1
        self.read()
        r = self.c.post(
            "/explain",
            json={"prompt": "hello"},
            headers={"Authorization": "Bearer " + self.a},
        )
        self.assertEqual(r.status_code, 429)
        self.assertEqual(r.headers["retry-after"], "30")

    def test_body_limit(self):
        self.assertEqual(
            self.c.post("/actions", json={"args": {"text": "a" * 132000}}).status_code,
            413,
        )

    def test_shadow_failure(self):
        with patch("service.predict", side_effect=RuntimeError("offline")):
            out = self.s.request(
                self.a, "read_document", {"id": "private"}, "Read guide"
            )
        self.assertEqual(out["decision"], "BLOCK")
        self.assertTrue(out["risk"]["shadow_unavailable"])

    def test_legacy_upgrade(self):
        f = self.path + ".old"
        with sqlite3.connect(f) as c:
            c.execute(
                "CREATE TABLE audit(id INTEGER PRIMARY KEY,body TEXT,digest TEXT)"
            )
            raw = json.dumps(
                dict(policy="v4", previous="genesis", actor="old"), sort_keys=True
            )
            c.execute("INSERT INTO audit VALUES(1,?,?)", (raw, self.s.digest(raw)))
            c.execute("PRAGMA user_version=4")
        c.close()
        upgraded = Store(f)
        self.assertTrue(
            upgraded.audit(upgraded.issue("inspect", "auditor"))["chain_valid"]
        )

    def test_deleted_prefix_blocks_write(self):
        self.read()
        aid = self.pending()
        with self.s.tx() as c:
            c.execute("DELETE FROM audit WHERE id=1")
        self.assertEqual(self.s.approve(self.r, aid)["decision"], "BLOCK")
        self.assertFalse(self.s.tickets(self.u))

    def test_root_loss_cannot_recover_by_appending(self):
        aid = self.pending()
        with self.s.tx() as c:
            c.execute("DELETE FROM journal")
        self.read()
        self.assertEqual(self.s.approve(self.r, aid)["decision"], "BLOCK")
        self.assertFalse(self.s.audit(self.u)["chain_valid"])

    def test_tail_deletion(self):
        self.read()
        self.read()
        with self.s.tx() as c:
            c.execute("DELETE FROM audit WHERE id=2")
        self.assertFalse(self.s.audit(self.u)["chain_valid"])

    def test_exact_bytes_required(self):
        aid = self.pending()
        with self.s.tx() as c:
            c.execute("UPDATE audit SET body=body || ' '")
        self.assertEqual(self.s.approve(self.r, aid)["decision"], "BLOCK")

    def test_replay_route(self):
        r = self.c.get("/replay")
        self.assertEqual(r.status_code, 200)
        self.assertIn("Recorded session", r.text)
        self.assertNotIn(self.r, r.text)
