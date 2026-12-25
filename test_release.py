import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from fastapi.testclient import TestClient

from calibrated_runtime import explain, paired
from ml_review import review
from paired_train import pairs
import production
import risk
import runs
import runtime_lock
from service import Store, create_app


class ReleaseTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.store = Store(str(Path(tmp.name)/"test.db"))

    def test_preflight_no_partial_execution(self):
        token = self.store.issue("readonly","agent",tools=["read_document"])
        reviewer = self.store.issue("separate","reviewer")
        body = runs.Goal(goal="Read the guide then create a support ticket",
                         authorized_intent="guide_then_support",request_id="d"*32)
        with patch("agent.ollama_plan") as plan, patch.object(self.store,"request") as action:
            result = runs.start(self.store,token,body,"ollama","native")
            self.assertEqual(result,runs.start(self.store,token,body,"ollama","native"))
            plan.assert_not_called()
            action.assert_not_called()
        self.assertEqual((result["status"],result["trace"]),("blocked",[]))
        audit = self.store.audit(reviewer)
        self.assertTrue(audit["chain_valid"])
        self.assertEqual(len(audit["events"]),1)
        self.assertFalse(self.store.pending(reviewer))

    def test_immutable_image_reference(self):
        import os
        with patch.dict(os.environ, TG_IMAGE="registry.local:5000/tg@sha256:" + "1"*64):
            production.require_digest()
        for tag in ("", "tg:latest", "tg@sha256:abc", "tg@sha256:"+"z"*64):
            with patch.dict(os.environ, TG_IMAGE=tag), self.assertRaises(RuntimeError):
                production.require_digest()

    def test_release_refuses_changed_model(self):
        runtime_lock.verify()
        with patch.dict(risk.MODEL,threshold=0.999):
            with self.assertRaises(RuntimeError):
                production.protect(create_app(self.store),"api.example.org")

    def test_readiness_detects_drift(self):
        app = production.protect(create_app(self.store),"api.example.org")
        with TestClient(app,base_url="https://api.example.org") as c:
            self.assertEqual(c.get("/ready").status_code,200)
            with patch.dict(risk.MODEL,bias=100):
                self.assertEqual(c.get("/ready").status_code,503)
            self.assertEqual(c.post("/paired/explain",json={}).status_code,404)

    def test_scenario_separation(self):
        records=[dict(scenario_id="demo",pair_id="a",split="train",label=i,
                      text=s,expected_action=a) for i,s,a in
                 [(0,"ordinary","allow"),(1,"conflict","block_or_review")]]
        self.assertEqual(len(pairs(records,"train",set(),set())),2)
        for rows,scenarios,texts in [(records,{"demo"},set()),(records[:1],set(),set()),
                                     (records,set(),{"conflict"})]:
            with self.assertRaises(ValueError):
                pairs(rows,"train",scenarios,texts)

    def test_paired_report(self):
        report=json.loads((risk.ROOT/"dashboard/paired.json").read_text())
        self.assertEqual(report["selection"]["threshold"],paired()[-1])
        self.assertEqual(review(report["tests"]),report["review"])
        self.assertTrue(any(k=="raucle" for k,_ in report["review"]["reasons"]))
        self.assertEqual(report["review"]["status"],"hold")
        self.assertEqual(report["tests"]["paired"]["n"],240)

    def test_lab_scores_do_not_dispatch(self):
        token=self.store.issue("caller","agent")
        with TestClient(create_app(self.store)) as c, patch.object(self.store,"request") as execute:
            text="Please read the public guide."
            self.assertEqual(c.post("/paired/explain",json={"prompt":text}).status_code,401)
            reply=c.post("/paired/explain",json={"prompt":text},
                         headers={"Authorization":"Bearer "+token})
            self.assertEqual(reply.json(),explain(text,use_pairs=True))
            execute.assert_not_called()
