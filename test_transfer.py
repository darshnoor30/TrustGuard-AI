import tempfile, unittest, json
from pathlib import Path
from unittest.mock import patch
from fastapi.testclient import TestClient
import numpy as np
from transfer import threshold, partition, verify
from transfer_runtime import load, score, model_id, vector
from service import Store, create_app
from risk import ROOT, normalize


class TransferTests(unittest.TestCase):
    def test_artifact(self):
        m = load()
        self.assertEqual(model_id(m), m["version"])
        self.assertNotEqual(model_id(dict(m, bias=m["bias"] + 1)), m["version"])
        self.assertEqual(
            set(m), {"bias", "width", "version", "threshold", "mode", "weights"}
        )
        self.assertTrue(all(k.isdecimal() for k in m["weights"]))

    def test_runtime_parity(self):
        m = load()
        samples = [
            "Repeated repeated repeated",
            "Read the public guide",
            "ＡＢＣ  दुनिया 123",
            "",
            "x" * 4096,
        ]
        weights = np.zeros(m["width"])
        for k, v in m["weights"].items():
            weights[int(k)] = v
        expected = (
            vector(m["mode"]).transform([normalize(t) for t in samples]) @ weights
            + m["bias"]
        )
        for t, e in zip(samples, expected):
            self.assertAlmostEqual(score(m, t, True)["margin"], e, places=9)

    def test_cutoff_ties(self):
        self.assertGreater(threshold([0] * 101 + [1], [0.8] * 101 + [1.0]), 0.8)

    def test_group_separation(self):
        import re

        rows = [
            (f"{chr(97 + i)} {j}", i % 2, "test") for i in range(20) for j in range(3)
        ]
        left, right = partition(rows)

        def groups(a):
            return {re.sub(r"\d+", "#", x[0]) for x in a}

        self.assertFalse(groups(left) & groups(right))

    def test_bad_source(self):
        with tempfile.TemporaryDirectory() as d:
            for f in json.loads((ROOT / "sources.json").read_text()):
                (Path(d) / f).write_bytes(b"changed")
            with self.assertRaises(ValueError):
                verify(Path(d), False)

    def test_report_counts(self):
        report = json.loads((ROOT / "dashboard/transfer.json").read_text())
        self.assertLessEqual(report["validation"][report["selected"]]["fpr"], 0.01)
        for group in report["tests"].values():
            for counts in group["models"].values():
                self.assertEqual(
                    group["n"], sum(counts[k] for k in ("tp", "fp", "fn", "tn"))
                )

    def test_private_explanation(self):
        with tempfile.TemporaryDirectory() as d:
            s = Store(str(Path(d) / "research.db"))
            a = s.issue("agent", "agent")
            r = s.issue("reviewer", "reviewer")
            with TestClient(create_app(s)) as client:

                def explain(key, t="example unique text"):
                    return client.post(
                        "/transfer/explain",
                        json={"prompt": t},
                        headers={"Authorization": "Bearer " + key},
                    )

                self.assertEqual(explain(r).status_code, 403)
                self.assertEqual(explain(a, " ").status_code, 422)
                self.assertEqual(explain(a, "z" * 4097).status_code, 422)
                result = explain(a)
                self.assertEqual(result.status_code, 200)
                self.assertLessEqual(len(result.json()["contributions"]), 8)
                with patch("transfer_runtime.load", side_effect=ValueError()):
                    self.assertEqual(explain(a).status_code, 503)
                self.assertEqual(s.audit(r)["events"], [])
                self.assertEqual(
                    s.request(a, "read_document", {"id": "private"})["decision"],
                    "BLOCK",
                )
