"""Cold-start a managed deployment with an isolated development issuer."""

import os, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
from fastapi.testclient import TestClient
from service import managed_app
from lab_identity import provision, mint


class DeploymentTests(unittest.TestCase):
    def test_cold_start(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d) / "secrets"
            provision(root)
            with self.assertRaises(FileExistsError):
                provision(root)
            env = dict(
                TRUSTGUARD_TENANT="lab",
                TRUSTGUARD_DB=str(root / "lab.db"),
                TRUSTGUARD_KEY_FILE=str(root / "ledger.key"),
                TRUSTGUARD_ISSUER_FILE=str(root / "identity" / "issuer.json"),
                TRUSTGUARD_DSN_FILE="",
            )
            with patch.dict(os.environ, env), TestClient(managed_app()) as client:
                self.assertTrue(client.get("/ready").json()["ready"])
                for role in ["agent", "reviewer", "auditor"]:
                    session = client.post(
                        "/sessions",
                        headers={"Authorization": "Bearer " + mint(root, role)},
                    ).json()
                    self.assertEqual(session["role"], role)
                    r = client.get(
                        "/operations",
                        headers={"Authorization": "Bearer " + session["token"]},
                    )
                    self.assertEqual(r.status_code == 200, role != "agent")
