import json, os, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
from lab_identity import provision, mint
from recovery import backup, restore
from service import configured_store


class RecoveryTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name) / "lab"
        provision(root)
        self.root = root
        self.source = root / "source.db"
        self.snap = root / "backup"
        self.dest = root / "fresh"
        env = patch.dict(
            os.environ,
            TRUSTGUARD_DB=str(self.source),
            TRUSTGUARD_TENANT="lab",
            TRUSTGUARD_DSN_FILE="",
            TRUSTGUARD_KEY_FILE=str(root / "ledger.key"),
            TRUSTGUARD_ISSUER_FILE=str(root / "identity/issuer.json"),
        )
        env.start()
        self.addCleanup(env.stop)
        self.s = configured_store()
        self.a = self.s.issuer.exchange(self.s, mint(root, "agent"))["token"]
        self.r = self.s.issuer.exchange(self.s, mint(root, "reviewer"))["token"]
        self.pending = self.s.request(self.a, "create_ticket", {"category": "support"})[
            "approval_id"
        ]

    def test_restore_fence(self):
        tag = backup(self.s, self.snap)
        stale = mint(self.root, "agent")
        before = self.source.read_bytes()
        report = restore(self.snap, self.dest, tag)
        self.assertEqual(self.source.read_bytes(), before)
        self.assertEqual(report["closed"], 1)
        with patch.dict(os.environ, TRUSTGUARD_DB=report["database"]):
            recovered = configured_store()
            with self.assertRaises(PermissionError):
                recovered.issuer.exchange(recovered, stale)
            with self.assertRaises(PermissionError):
                recovered.approve(self.r, self.pending)
            with recovered.tx() as c:
                self.assertTrue(recovered.verify_rows(c)["chain_valid"])
                self.assertEqual(
                    c.execute("SELECT count(*) FROM seals").fetchone()[0], 0
                )

    def test_wrong_anchor(self):
        backup(self.s, self.snap)
        with self.assertRaises(ValueError):
            restore(self.snap, self.dest, "0" * 64)
        self.assertFalse(self.dest.exists())

    def test_manifest_changed(self):
        tag = backup(self.s, self.snap)
        path = self.snap / "manifest.json"
        record = json.loads(path.read_bytes())
        record["meta"]["tickets"] = 99
        path.write_text(json.dumps(record))
        with self.assertRaises(ValueError):
            restore(self.snap, self.dest, tag)

    def test_corrupt_bytes(self):
        tag = backup(self.s, self.snap)
        with (self.snap / "snapshot.db").open("ab") as stream:
            stream.write(b"unexpected")
        with self.assertRaises(ValueError):
            restore(self.snap, self.dest, tag)
        self.assertFalse((self.dest / "restored.db").exists())

    def test_refuse_overwrite(self):
        tag = backup(self.s, self.snap)
        with self.assertRaises(FileExistsError):
            backup(self.s, self.snap)
        self.dest.mkdir()
        with self.assertRaises(FileExistsError):
            restore(self.snap, self.dest, tag)

    def test_inconsistent_ticket(self):
        self.s.approve(self.r, self.pending)
        with self.s.tx() as c:
            c.execute("UPDATE tickets SET category='maintenance'")
        with self.assertRaises(ValueError):
            backup(self.s, self.snap)
        self.assertFalse((self.snap / "manifest.json").exists())

    def test_wrong_key(self):
        tag = backup(self.s, self.snap)
        other = self.root / "other.key"
        other.write_bytes(os.urandom(32))
        with (
            patch.dict(os.environ, TRUSTGUARD_KEY_FILE=str(other)),
            self.assertRaises(ValueError),
        ):
            restore(self.snap, self.dest, tag)

    def test_wrong_tenant(self):
        tag = backup(self.s, self.snap)
        with (
            patch.dict(os.environ, TRUSTGUARD_TENANT="other"),
            self.assertRaises(ValueError),
        ):
            restore(self.snap, self.dest, tag)
