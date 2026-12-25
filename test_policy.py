import json, unittest
import numpy as np
from risk import ROOT
from operating_policy import cutoff, decide, prompts


class PolicyTests(unittest.TestCase):
    def test_ties(self):
        scores = [0.7] * 10 + [0.01] * 90
        self.assertEqual(sum(v >= cutoff(scores, 0.05) for v in scores), 0)
        self.assertEqual(sum(v >= cutoff(scores, 0.1) for v in scores), 10)

    def test_invalid(self):
        for data, b in [([], 0), ([np.nan], 0.5), ([1], 1), ([1], -0.1)]:
            with self.assertRaises(ValueError):
                cutoff(data, b)

    def test_agreement(self):
        flags = decide(
            np.array([0.1, 0.6, 0.8]), np.array([0.8, 0.3, 0.7]), dict(t=0.6, c=0.7)
        )
        self.assertEqual(flags.tolist(), [False, False, True])

    def test_no_execution(self):
        source = """raise RuntimeError()
class Sample:
    PROMPT=f'Please read {unknown()}' + ' now'
"""
        self.assertEqual(prompts(source), ["Please read  [slot]  now"])
        with self.assertRaises(ValueError):
            prompts("class Sample: PROMPT=danger()")

    def test_monotone(self):
        report = json.loads((ROOT / "dashboard/policies.json").read_text())
        for key, budget in [("balanced", 0.05), ("strict", 0.01), ("tight", 0.001)]:
            self.assertLessEqual(report["rules"][key]["validation"]["fpr"], budget)
        for group in report["tests"].values():
            for metric in ["tp", "fp"]:
                counts = [
                    group["rates"][k][metric] for k in ["balanced", "strict", "tight"]
                ]
                self.assertEqual(counts, sorted(counts, reverse=True))
            for data in group["rates"].values():
                self.assertEqual(
                    sum(data[k] for k in ["tp", "tn", "fp", "fn"]), group["n"]
                )
