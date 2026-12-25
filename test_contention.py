import unittest, tempfile
from pathlib import Path
from unittest.mock import patch
from contention import run
from service import Store


class ContentionTests(unittest.TestCase):
    def test_busy_then_retry(self):
        from fastapi.testclient import TestClient
        from service import create_app

        with tempfile.TemporaryDirectory() as d:
            s = Store(str(Path(d) / "queue.db"))
            a = s.issue("agent", "agent")
            r = s.issue("reviewer", "reviewer")
            aid = s.request(a, "create_ticket", {"category": "support"})["approval_id"]
            with TestClient(create_app(s)) as client:

                def submit():
                    return client.post(
                        "/approvals",
                        headers={"Authorization": "Bearer " + r},
                        json={"approval_id": aid},
                    )

                with patch.object(s, "_writer") as lock:
                    lock.acquire.return_value = False
                    response = submit()
                    self.assertEqual(response.status_code, 503)
                    self.assertEqual(response.headers["Retry-After"], "1")
                    lock.release.assert_not_called()
                self.assertEqual(s.tickets(r), [])
                self.assertEqual(submit().json()["decision"], "ALLOW")
                self.assertEqual(len(s.tickets(r)), 1)

    def test_races(self):
        d = run(4, 2)
        self.assertEqual(d["requests"], 24)
        self.assertEqual(d["replays_blocked"], 18)
        self.assertIn(d["tickets"], (2, 3, 4))

    def test_rollback_after_ticket_before_audit(self):
        with tempfile.TemporaryDirectory() as d:
            path = str(Path(d) / "test.db")
            s = Store(path)
            a = s.issue("a", "agent")
            r = s.issue("r", "reviewer")
            aid = s.request(a, "create_ticket", {"category": "support"})["approval_id"]
            with patch.object(
                s, "record", side_effect=RuntimeError("simulated audit failure")
            ):
                with self.assertRaisesRegex(RuntimeError, "simulated audit failure"):
                    s.approve(r, aid)
            recovered = Store(path)
            self.assertEqual(recovered.tickets(r), [])
            self.assertEqual(len(recovered.pending(r)), 1)
            self.assertEqual(recovered.approve(r, aid)["decision"], "ALLOW")
            self.assertEqual(recovered.approve(r, aid)["decision"], "BLOCK")
            self.assertEqual(len(recovered.tickets(r)), 1)
            self.assertTrue(recovered.audit(r)["chain_valid"])
