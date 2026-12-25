import copy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
import numpy as np
from scipy.special import expit

from calibrated_runtime import checksum, explain, load, probabilities, restore
from calibrated_train import group, reliability, source_weights, split
from ml_review import review
from risk import ROOT, normalize
from service import Store, create_app
import production


class CalibratedTests(unittest.TestCase):
    def setUp(self):
        self.report = json.loads((ROOT/"dashboard/calibrated.json").read_text())

    def test_digit_and_format_groups(self):
        rows = [(f"Group {chr(65+i)} example {n}", i % 2, "primary")
                for i in range(24) for n in (1, 2)]
        parts = split(rows)
        self.assertEqual(sum(map(len, parts)), len(rows))
        self.assertEqual(group("Ａ\u200b １４"), group("a 9"))
        groups = [{group(t) for t, _, _ in part} for part in parts]
        self.assertEqual(sum(map(len,groups)),len(set.union(*groups)))

    def test_weight_budget(self):
        rows = [("a",1,"x"),("b",0,"y"),("c",0,"z"),("d",0,"z")]
        np.testing.assert_allclose(source_weights(rows), [2,1,.5,.5])

    def test_probability_edges(self):
        self.assertEqual(reliability([0,1],[0.,1.])["ece"],0)
        self.assertEqual(reliability([0,1],[1.,0.])["brier"],1)

    def test_reject_changed_artifact(self):
        with self.assertRaises(ValueError):
            restore(ROOT/"calibrated.npz", "0"*64)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/"bad.npz"
            np.savez(path,mode="word",weights=np.array([np.nan]),params=[0,1,0,.5])
            with self.assertRaises(ValueError):
                restore(path,checksum(path))

    def test_channel_contributions(self):
        text = "PrivateMarker987 read the handbook"
        response = explain(text)
        self.assertNotIn("PrivateMarker", json.dumps(response))
        expected = probabilities(load(),[normalize(text)])[0]
        value = response["base_log_odds"] + sum(c["log_odds"] for c in response["contributions"])
        self.assertAlmostEqual(expit(value),expected)
        self.assertAlmostEqual(response["score"],expected)
        self.assertEqual(response["flagged"],expected >= response["threshold"])

    def test_selection_and_review(self):
        r = self.report
        for trial in r["trials"]:
            for item in trial["negative_groups"].values():
                self.assertLessEqual(item["fpr"], .01)
        self.assertEqual(review(r["tests"]),r["review"])
        self.assertEqual(r["review"]["status"],"hold")
        bad = copy.deepcopy(r["tests"])
        bad["primary"]["methods"]["calibrated"]["fn"] += 1
        with self.assertRaises(ValueError):
            review(bad)
        del bad["primary"]
        with self.assertRaises(KeyError):
            review(bad)

    def test_lab_permissions_and_no_execution(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = Store(str(Path(tmp)/"local.db"))
            a = store.issue("agent","agent")
            r = store.issue("human","reviewer")
            with TestClient(create_app(store)) as client:
                def call(token, text="Create a support ticket"):
                    return client.post("/calibrated/explain",json={"prompt":text},
                                       headers={"Authorization":"Bearer "+token})
                self.assertEqual(call(r).status_code,403)
                self.assertEqual(call(a," ").status_code,422)
                self.assertTrue(call(a).json()["advisory_only"])
                with patch("calibrated_runtime.load",side_effect=ValueError):
                    self.assertEqual(call(a).status_code,503)
                self.assertFalse(store.tickets(r))
                self.assertFalse(store.pending(r))
                self.assertNotIn("Create a support ticket",json.dumps(store.audit(r)))

    def test_production_excludes_explanation(self):
        self.assertNotIn(("POST","/calibrated/explain"), production.AUTH)
        self.assertNotIn(("POST","/calibrated/explain"), production.PUBLIC)
