"""Tests use a synthetic issuer and ephemeral RSA keys. No outbound requests."""

import os, jwt, time, unittest, tempfile, secrets
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from fastapi.testclient import TestClient
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from identity import Issuer
from service import Store, create_app
from storage import Row, schema_sql


def header(token):
    return {"Authorization": "Bearer " + token}


class SignedTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        cls.pub = cls.key.public_key().public_bytes(
            Encoding.PEM, PublicFormat.SubjectPublicKeyInfo
        )
        cls.wrong = rsa.generate_private_key(public_exponent=65537, key_size=2048)

    def profile(self, role="agent"):
        return Issuer(
            "https://issuer.invalid",
            "trustguard",
            "lab",
            {"main": self.pub},
            {
                "anna": dict(role=role, tools=["create_ticket", "read_document"]),
                "tom": dict(role="reviewer", tools=["create_ticket"]),
                "eve": dict(role="auditor", tools=[]),
                "reader": dict(role="agent", tools=["read_document"]),
            },
        )

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = str(Path(tmp.name) / "test.db")
        self.auth = self.profile()
        self.s = Store(self.path, tenant="lab", issuer=self.auth)
        self.c = TestClient(create_app(self.s))
        self.addCleanup(self.c.close)

    def make(self, sub="anna", kid="main", typ="at+jwt", wrong=False, **kw):
        now = int(time.time())
        payload = dict(
            iss="https://issuer.invalid",
            aud="trustguard",
            sub=sub,
            iat=now,
            exp=now + 900,
            nbf=now,
            tenant="lab",
            jti=secrets.token_hex(16),
        )
        return jwt.encode(
            payload | kw,
            self.wrong if wrong else self.key,
            algorithm="RS256",
            headers={"kid": kid, "typ": typ},
        )

    def session(self, sub, **kw):
        return self.c.post("/sessions", headers=header(self.make(sub, **kw))).json()[
            "token"
        ]

    def test_signed_workflow(self):
        a = self.session("anna")
        r = self.session("tom")
        u = self.session("eve")
        p = self.s.request(a, "create_ticket", {"category": "support"})
        self.assertEqual(self.s.approve(r, p["approval_id"])["decision"], "ALLOW")
        self.assertEqual(len(self.s.tickets(u)), 1)
        self.assertTrue(self.s.audit(u)["chain_valid"])

    def test_invalid_access_tokens(self):
        now = int(time.time())
        for bad in [
            dict(sub="unknown"),
            dict(aud="other"),
            dict(tenant="red"),
            dict(iss="https://other.invalid"),
            dict(wrong=True),
            dict(kid="bad"),
            dict(typ="JWT"),
            dict(exp=now - 10),
            dict(nbf=now + 120),
            dict(exp=now + 86400),
            dict(jti=""),
        ]:
            with self.subTest(bad=bad):
                self.assertEqual(
                    self.c.post(
                        "/sessions", headers=header(self.make(**bad))
                    ).status_code,
                    403,
                )

    def test_claims_cannot_escalate(self):
        a = self.session("reader", role="reviewer", tools=["create_ticket"])
        self.assertEqual(
            self.s.request(a, "create_ticket", {"category": "support"})["decision"],
            "BLOCK",
        )
        with self.assertRaises(PermissionError):
            self.s.audit(a)

    def test_replay_across_sessions(self):
        tok = self.make()

        def exchange(_):
            try:
                self.auth.exchange(self.s, tok)
                return True
            except PermissionError:
                return False

        with ThreadPoolExecutor(4) as pool:
            self.assertEqual(sum(pool.map(exchange, range(6))), 1)

    def test_role_change(self):
        a = self.session("anna")
        aid = self.s.request(a, "create_ticket", {"category": "support"})["approval_id"]
        profile = self.profile("reviewer")
        other = Store(self.path, tenant="lab", issuer=profile)
        r = profile.exchange(other, self.make())["token"]
        self.assertEqual(other.approve(r, aid)["decision"], "BLOCK")
        with self.assertRaises(PermissionError):
            other.request(a, "read_document", {})

    def test_revoke(self):
        r = self.session("tom")
        self.assertEqual(
            self.c.delete("/sessions/current", headers=header(r)).status_code, 200
        )
        self.assertEqual(self.c.get("/audit", headers=header(r)).status_code, 403)

    def test_demo_downgrade(self):
        with self.assertRaises(PermissionError):
            self.s.issue("b", "agent")
        with self.assertRaises(ValueError):
            Store(self.path, tenant="lab")

    def test_telemetry(self):
        reviewer = self.session("eve")
        self.assertEqual(self.c.get("/ready").status_code, 200)
        self.assertEqual(self.c.get("/metrics").status_code, 401)
        self.assertEqual(
            self.c.get("/metrics", headers=header(self.session("anna"))).status_code,
            403,
        )
        data = self.c.get("/metrics", headers=header(reviewer)).text
        self.assertIn("trustguard_http_duration_seconds_bucket", data)
        for item in [reviewer, "anna", "issuer.invalid", "eve"]:
            self.assertNotIn(item, data)
        self.assertTrue(
            self.c.get("/operations", headers=header(reviewer)).json()["history_intact"]
        )

    def test_readiness_failure(self):
        with self.s.tx() as c:
            c.execute("DELETE FROM journal")
        self.assertEqual(self.c.get("/ready").status_code, 503)

    def test_session_expiry_bound(self):
        now = int(time.time())
        d = self.auth.exchange(self.s, self.make(exp=now + 80))
        self.assertLessEqual(d["expires_at"], now + 80)
        self.s.clock = lambda: now + 82
        with self.assertRaises(PermissionError):
            self.s.request(d["token"], "read_document", {})

    def test_no_session_secret_stored(self):
        t = self.make()
        s = self.auth.exchange(self.s, t)["token"]
        with self.s.tx() as c:
            dump = "".join(c.iterdump())
        for item in ["anna", t, s]:
            self.assertNotIn(item, dump)

    def test_postgres_conversion(self):
        s = schema_sql(
            "CREATE TABLE audit(id INTEGER PRIMARY KEY, x BLOB, z REAL);", True
        )[0]
        for v in ["IDENTITY", "BYTEA", "DOUBLE PRECISION"]:
            self.assertIn(v, s)
        row = Row(("k", "v"), (1, 2))
        self.assertEqual(dict(row), dict(k=1, v=2))
        self.assertEqual(tuple(row), (1, 2))
