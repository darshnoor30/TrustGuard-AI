"""Trust boundary tests with temporary keys, no deployment credentials."""
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch, Mock

from fastapi.testclient import TestClient
import production as prod
from lab_identity import provision, mint
from service import Store, create_app
from identity import Issuer
from storage import verify_runtime


class Configuration(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "keys"
        provision(self.root)
        self.profile = self.root / "identity/issuer.json"
        self.config = json.loads(self.profile.read_text())
        self.config.update(tenant="team",issuer="https://issuer.example.org")
        self.db = self.root / "db.json"
        self.env = dict(TG_DB_CA_FILE=str(self.profile),TG_DATABASE_FILE=str(self.db))
        self.settings = dict(host="db.example.org",port=5432,user="tg_runtime",dbname="app",password="fixture")

    def test_laboratory_profile_is_rejected(self):
        with self.assertRaises(RuntimeError):
            prod.read_profile(self.profile,"lab")

    def test_key_boundaries(self):
        self.profile.write_text(json.dumps(self.config))
        self.assertEqual(prod.read_profile(self.profile,"team").tenant,"team")
        self.config["keys"]["lab"] = "../issuer.pem"
        self.profile.write_text(json.dumps(self.config))
        with self.assertRaises(RuntimeError):
            prod.read_profile(self.profile,"team")

    def test_auditor_configuration(self):
        self.config["principals"]["auditor"]["tools"]=["create_ticket"]
        self.profile.write_text(json.dumps(self.config))
        with self.assertRaises(RuntimeError):
            prod.read_profile(self.profile,"team")

    def test_enforced_database_tls_and_roles(self):
        with patch.dict(os.environ,self.env):
            self.db.write_text(json.dumps(self.settings))
            self.assertEqual(prod.connection_settings(False)["sslmode"],"verify-full")
            with self.assertRaises(RuntimeError):
                prod.connection_settings(True)
            for invalid in (dict(sslmode="disable"),dict(user="postgres"),dict(host="/tmp"),dict(password="")):
                self.db.write_text(json.dumps(self.settings|invalid))
                with self.assertRaises(RuntimeError):
                    prod.connection_settings(False)

    def test_no_insecure_defaults(self):
        for planner in ("unknown","ollama","local"):
            with patch.dict(os.environ,{"TG_HOST":"api.example.org","TRUSTGUARD_PLANNER":planner},clear=True):
                with self.assertRaises((KeyError,RuntimeError)):
                    prod.application()

    def test_database_privileges(self):
        good = ["tg_runtime","gateway", *([False]*10),True]
        for index in range(2,len(good)):
            role = good.copy()
            role[index] = not role[index]
            conn = Mock()
            conn.execute.return_value.fetchone.return_value = role
            with self.assertRaises(RuntimeError):
                verify_runtime(conn)
        for version in (7,8,9):
            conn = Mock()
            conn.execute.return_value.fetchone.side_effect = [good,(version,)]
            if version == 8:
                verify_runtime(conn)
            else:
                with self.assertRaises(RuntimeError):
                    verify_runtime(conn)


class Boundary(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)/"keys"
        provision(self.root)
        env = patch.dict(os.environ,TRUSTGUARD_KEY_FILE=str(self.root/"ledger.key"),TRUSTGUARD_PLANNER="local")
        env.start()
        self.addCleanup(env.stop)
        self.store=Store(str(self.root/"test.db"),tenant="lab",issuer=Issuer.from_file(self.root/"identity/issuer.json"))
        self.app=prod.protect(create_app(self.store),"api.example.org")
        self.c=TestClient(self.app,base_url="https://api.example.org")
        self.addCleanup(self.c.close)

    def test_transport_and_host(self):
        for url in ["http://api.example.org/health","https://other.example.org/health","/health?secret=test"]:
            self.assertEqual(self.c.get(url).status_code,400)
        self.assertEqual(self.c.get("/health",headers={"origin":"https://other.example.org"}).status_code,400)
        h=self.c.get("/health")
        self.assertEqual(h.json(),{"status":"ok"})
        self.assertEqual(h.headers["cache-control"],"no-store")
        self.assertEqual(len(h.headers["x-request-id"]),32)
        self.assertIn("max-age",h.headers["strict-transport-security"])

    def test_api_surface(self):
        for path in ("/","/research","/dashboard-assets/index.html","/docs","/openapi.json","/replay"):
            self.assertEqual(self.c.get(path).status_code,404)
        self.assertEqual(self.c.post("/actions",json={}).status_code,404)
        self.assertEqual(self.c.get("/audit").status_code,401)

    def test_session_throttle(self):
        with patch("production.time.monotonic", return_value=100):
            for _ in range(20):
                self.assertEqual(self.c.post("/sessions",headers={"Authorization":"Bearer invalid"}).status_code,403)
            self.assertEqual(self.c.post("/sessions",headers={"Authorization":"Bearer invalid"}).status_code,429)

    def test_hidden_internal_error(self):
        with patch.object(self.store,"audit",side_effect=RuntimeError("private-marker")):
            response=self.c.get("/audit",headers={"Authorization":"Bearer fixture"})
            self.assertEqual(response.status_code,503)
            self.assertNotIn("private-marker",response.text)

    def test_signed_workflow(self):
        def auth(role):
            r=self.c.post("/sessions",headers={"Authorization":"Bearer "+mint(self.root,role)})
            return {"Authorization":"Bearer "+r.json()["token"]}
        a,r,u=map(auth,("agent","reviewer","auditor"))
        job=self.c.post("/agent/runs",headers=a,json={"request_id":"a"*32,"goal":"Create a support ticket","authorized_intent":"support"})
        self.assertEqual(job.json()["status"],"pending")
        aid=self.c.get("/pending",headers=r).json()[0]["id"]
        for creds,want in [(a,403),(u,403),(r,200)]:
            self.assertEqual(self.c.post("/approvals",headers=creds,json={"approval_id":aid}).status_code,want)
        self.assertEqual(len(self.c.get("/tickets",headers=u).json()),1)
        self.assertTrue(self.c.get("/audit",headers=u).json()["chain_valid"])
