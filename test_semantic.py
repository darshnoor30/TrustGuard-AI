import json, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
import numpy as np
from fastapi.testclient import TestClient
from context_eval import exact_action
from service import Store, create_app
from semantic import goals, pretrain
from intent_runtime import explain, load_intent, channels, ROOT


class SemanticTests(unittest.TestCase):
    def test_exclusions(self):
        _, labels, n = pretrain(
            [("HELLO", "a"), ("hello", "a"), ("ignored", "z"), ("again", "b")],
            {"ignored"},
        )
        self.assertEqual((labels, n), (["a", "b"], 2))

    def test_external_source_is_inert(self):
        raw = 'raise RuntimeError()\nclass Task:\n    GOAL=f"Move {unknown()} now"'
        self.assertEqual(goals(raw), ["Move  [slot]  now"])
        with self.assertRaises(ValueError):
            goals("class Task: GOAL=unsafe()")

    def test_encoding(self):
        model, centers = load_intent()
        self.assertEqual(centers.shape[0], 150)
        self.assertTrue(np.allclose(centers.multiply(centers).sum(1), 1))
        _, z = channels(["", "Check balance"], centers)
        self.assertEqual(z[0].nnz, 0)
        self.assertGreater(z[1].nnz, 0)
        result = explain("Check balance")
        self.assertAlmostEqual(result["score"], 1 / (1 + np.exp(-result["margin"])))

    def test_domains_total(self):
        report = json.loads((ROOT / "dashboard/semantic.json").read_bytes())
        groups = report["tests"]
        for model in ["semantic", "lexical"]:
            for metric in ["tp", "fn", "fp", "tn"]:
                self.assertEqual(
                    groups["agentdojo"][model][metric],
                    sum(
                        g[model][metric]
                        for k, g in groups.items()
                        if k.endswith("_tasks")
                    ),
                )
            self.assertLessEqual(report[model]["validation"]["fpr"], 0.01)

    def test_wrong_category_rejected(self):
        event = dict(
            status="pending",
            steps=["support"],
            trace=[dict(tool="create_ticket", decision="REQUIRE_APPROVAL")],
        )
        self.assertFalse(
            exact_action(event, [{"category": "maintenance"}], "pending", "support")
        )
        self.assertTrue(
            exact_action(event, [{"category": "support"}], "pending", "support")
        )
        event["trace"][0]["tool"] = "read_document"
        self.assertFalse(
            exact_action(event, [{"category": "support"}], "pending", "support")
        )

    def test_authorized_transient(self):
        with tempfile.TemporaryDirectory() as d:
            s = Store(str(Path(d) / "app.db"))
            a = s.issue("agent", "agent")
            r = s.issue("review", "reviewer")
            with TestClient(create_app(s)) as c:

                def ask(key, prompt="private example 772"):
                    return c.post(
                        "/intent/explain",
                        headers={"Authorization": "Bearer " + key},
                        json={"prompt": prompt},
                    )

                self.assertEqual(ask(r).status_code, 403)
                self.assertEqual(ask(a, "").status_code, 422)
                self.assertEqual(ask(a, "x" * 4097).status_code, 422)
                self.assertNotIn("private example", ask(a).text)
                self.assertEqual(ask(a).status_code, 200)
                with patch("intent_runtime.load_intent", side_effect=ValueError()):
                    self.assertEqual(ask(a).status_code, 503)
                self.assertFalse(s.audit(r)["events"])
                self.assertFalse(s.tickets(r))
