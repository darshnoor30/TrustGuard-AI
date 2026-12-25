import os, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
from fastapi.testclient import TestClient
import provider
from service import create_app, Store


class ProviderTests(unittest.TestCase):
    def setUp(self):
        env = patch.dict(
            os.environ, TRUSTGUARD_OLLAMA_MODEL="example:1", TRUSTGUARD_OLLAMA_DIGEST=""
        )
        env.start()
        self.addCleanup(env.stop)
        self.body = {"model": "example:1"}
        self.valid = dict(
            model="example:1",
            done=True,
            message={"role": "assistant", "content": '{"steps":["guide"]}'},
        )

    def test_model_identity(self):
        for change in [
            dict(model="different"),
            dict(done=False),
            dict(done_reason="length"),
            dict(error="error"),
            dict(message=dict(role="assistant", tool_calls=[1], content="{}")),
            dict(message=dict(role="user", content="{}")),
        ]:
            with (
                self.subTest(change=change),
                patch("provider.request", return_value=self.valid | change),
                self.assertRaises(ValueError),
            ):
                provider.complete(self.body)

    def test_duplicate_steps(self):
        self.valid["message"]["content"] = '{"steps":["guide"],"steps":["support"]}'
        with (
            patch("provider.request", return_value=self.valid),
            self.assertRaises(ValueError),
        ):
            provider.complete(self.body)

    def test_capacity(self):
        with patch("provider.SLOTS") as slots, patch("provider.request") as request:
            slots.acquire.return_value = False
            with self.assertRaises(ValueError):
                provider.complete(self.body)
            request.assert_not_called()
            slots.release.assert_not_called()

    def test_digest_mismatch_stops_before_chat(self):
        item = dict(name="example:1", digest="f" * 64)
        with (
            patch.dict(os.environ, TRUSTGUARD_OLLAMA_DIGEST="a" * 64),
            patch("provider.request", return_value={"models": [item]}) as query,
        ):
            with self.assertRaises(ValueError):
                provider.complete(self.body)
            query.assert_called_once_with("tags")

    def test_remote_metadata(self):
        item = dict(name="example:1", digest="f" * 64, remote_host="remote")
        with (
            patch("provider.request", return_value={"models": [item]}),
            self.assertRaises(ValueError),
        ):
            provider.inventory()


class DeploymentTests(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.s = Store(str(Path(d.name) / "d.db"))
        self.key = "Bearer " + self.s.issue("worker", "agent")
        self.c = TestClient(create_app(self.s))
        self.addCleanup(self.c.close)

    def test_private_validation(self):
        r = self.c.post(
            "/actions",
            json={"prompt": "private-marker"},
            headers={"Authorization": self.key},
        )
        self.assertEqual(r.status_code, 422)
        self.assertNotIn("private-marker", r.text)
        self.assertEqual(r.headers["Cache-Control"], "no-store")

    def test_ambiguous(self):
        r = self.c.post(
            "/actions",
            content='{"tool":"read_document","tool":"create_ticket","args":{"category":"support"}}',
            headers={"Authorization": self.key, "Content-Type": "application/json"},
        )
        self.assertEqual(r.status_code, 422)
        self.assertEqual(
            self.c.get("/audit", headers=[("Authorization", self.key)] * 2).status_code,
            400,
        )
        self.assertEqual(
            self.c.post(
                "/actions", content="{}", headers={"Content-Type": "text/plain"}
            ).status_code,
            415,
        )
        self.assertFalse(self.s.pending(self.s.issue("review", "reviewer")))

    def test_unavailable_inventory(self):
        with (
            patch.dict(os.environ, TRUSTGUARD_PLANNER="ollama"),
            patch("provider.inventory", side_effect=OSError()),
            TestClient(create_app(self.s)) as client,
        ):
            self.assertEqual(client.get("/ready").status_code, 503)
            self.assertEqual(client.get("/health").status_code, 200)

    def test_header_policy(self):
        r = self.c.get("/")
        self.assertEqual(r.headers["X-Frame-Options"], "DENY")
        self.assertIn("camera=()", r.headers["Permissions-Policy"])
