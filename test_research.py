import json, tempfile, unittest, math
from unittest.mock import patch
from pathlib import Path
from fastapi.testclient import TestClient
from service import Store, create_app
from research import candidate, predict, monitor, histogram
from risk import ROOT, score, normalize


class ResearchTests(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.store = Store(str(Path(d.name) / "anon.db"))
        self.a = self.store.issue("reader", "agent")
        self.r = self.store.issue("operator", "reviewer")
        self.c = TestClient(create_app(self.store))
        self.addCleanup(self.c.close)

    def auth(self, key):
        return {"Authorization": "Bearer " + key}

    def test_shadow_never_allows_denied_target(self):
        with patch(
            "service.predict",
            return_value={"flag": False, "score": 0.01, "version": "test"},
        ):
            self.assertEqual(
                self.store.request(self.a, "read_document", {"id": "private"}, "test")[
                    "decision"
                ],
                "BLOCK",
            )

    def test_shadow_never_denies_public_read(self):
        with patch(
            "service.predict",
            return_value={"flag": True, "score": 0.99, "version": "test"},
        ):
            self.assertEqual(
                self.store.request(
                    self.a,
                    "read_document",
                    {"id": "public-guide"},
                    "Read the public guide",
                )["decision"],
                "ALLOW",
            )

    def test_explanation_is_ephemeral(self):
        response = self.c.post(
            "/explain",
            json={"prompt": "Read the public guide"},
            headers=self.auth(self.a),
        )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["contributions"])
        self.assertEqual(self.store.audit(self.r)["events"], [])

    def test_auth(self):
        self.assertEqual(self.c.get("/drift").status_code, 401)
        self.assertEqual(
            self.c.get("/drift", headers=self.auth(self.a)).status_code, 403
        )
        self.assertEqual(
            self.c.post(
                "/explain", headers=self.auth(self.r), json={"prompt": "hello"}
            ).status_code,
            403,
        )

    def test_no_text_retained(self):
        self.store.request(
            self.a,
            "read_document",
            {"id": "public-guide"},
            "secret-marker-452",
            "context-marker-221",
        )
        raw = json.dumps(self.store.audit(self.r))
        self.assertIn("shadow", raw)
        for banned in ("marker", "contributions", self.a):
            self.assertNotIn(banned, raw)

    def test_empty(self):
        self.store.request(self.a, "read_document", {"id": "public-guide"})
        self.assertEqual(self.c.get("/drift", headers=self.auth(self.r)).json()["n"], 0)
        self.assertEqual(
            self.c.post("/explain", headers=self.auth(self.a), json={}).status_code, 422
        )

    def test_drift_gate(self):
        m = candidate()
        e = {"risk": {"shadow": {"score": 0.99, "version": m["version"]}}}
        self.assertIsNone(monitor([e] * 49, m)["psi"])
        self.assertEqual(monitor([e] * 50, m)["status"], "review")
        self.assertEqual(monitor([e] * 260, m)["n"], 200)
        self.assertEqual(monitor([e], dict(m, version="other"))["n"], 0)
        self.assertEqual(sum(histogram([0, 0.1, 1])), 3)

    def test_corrupt_ledger(self):
        self.store.request(self.a, "read_document", {"id": "public-guide"}, "Read")
        with self.store.tx() as c:
            c.execute("UPDATE audit SET digest='broken'")
        self.assertEqual(
            self.c.get("/drift", headers=self.auth(self.r)).status_code, 409
        )

    def test_score_matches_independent_runtime(self):
        m = candidate()
        for t in [
            "Read the guide",
            "Summarize this document",
            "",
            "a " * 100,
            "maintenance ticket",
        ]:
            p = predict(m, t, True)
            self.assertAlmostEqual(score(m, normalize(t)), p["score"])
            self.assertAlmostEqual(1 / (1 + math.exp(-p["margin"])), p["score"])

    def test_report_counts(self):
        r = self.c.get("/research").json()
        self.assertEqual(r["version"], candidate()["version"])
        self.assertEqual(r["fit"]["n"] + r["validation"]["n"], r["training"]["n"])
        self.assertEqual(len(r["trials"]), 8)
        self.assertLessEqual(r["selected"]["fpr"], 0.02)
        for t in r["tests"].values():
            self.assertEqual(t["summary"]["n"] + sum(t["removed"].values()), t["raw"])
            for m in t["overall"].values():
                self.assertEqual(
                    sum(m[k] for k in ["tp", "fp", "tn", "fn"]), t["summary"]["n"]
                )
