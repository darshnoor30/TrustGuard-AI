import os
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import Mock, patch

from delivery import DeliveryStore, desk_client
from delivery_eval import desk, remote


class DeliveryTests(unittest.TestCase):
    def setUp(self):
        env = patch.dict(os.environ, TRUSTGUARD_KEY_FILE="")
        env.start()
        self.addCleanup(env.stop)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.db = DeliveryStore(str(self.root/"gateway.db"))
        self.agent = self.db.issue("agent","agent")
        self.reviewer = self.db.issue("review","reviewer")
        self.aid = self.db.request(self.agent,"create_ticket",{"category":"support"})["approval_id"]

    def test_pending_and_rejected(self):
        send = Mock()
        self.assertEqual(self.db.deliver_one(send),"idle")
        self.db.approve(self.reviewer,self.aid,False)
        self.assertEqual(self.db.deliver_one(send),"idle")
        send.assert_not_called()

    def test_approval_rollback_includes_queue(self):
        with patch.object(self.db,"record",side_effect=sqlite3.OperationalError("interrupted")):
            with self.assertRaises(sqlite3.OperationalError):
                self.db.approve(self.reviewer,self.aid)
        self.assertFalse(self.db.tickets(self.reviewer))
        self.assertEqual(self.db.deliver_one(Mock()),"idle")
        self.assertEqual(self.db.approve(self.reviewer,self.aid)["decision"],"ALLOW")

    def test_tampered_queue(self):
        self.db.approve(self.reviewer,self.aid)
        send = Mock()
        with self.db.tx() as c:
            c.execute("UPDATE delivery SET category='maintenance'")
        with self.assertRaises(ValueError):
            self.db.deliver_one(send)
        send.assert_not_called()

    def test_forged_confirmation_and_deleted_job(self):
        self.db.approve(self.reviewer,self.aid)
        for statement in ("UPDATE delivery SET receipt=99","DELETE FROM delivery"):
            with self.db.tx() as c:
                c.execute(statement)
            with self.assertRaises(ValueError):
                self.db.deliver_one(Mock())

    def test_wrong_receipt_and_ack_rollback(self):
        self.db.approve(self.reviewer,self.aid)
        def response(key,cat):
            return dict(op=key,category=cat,receipt=3)
        with self.assertRaises(ValueError):
            self.db.deliver_one(lambda op,cat: response("wrong",cat))
        with patch.object(self.db,"record",side_effect=sqlite3.OperationalError("interrupted")):
            with self.assertRaises(sqlite3.OperationalError):
                self.db.deliver_one(response)
        self.assertEqual(self.db.deliver_one(response),"confirmed")
        self.assertEqual(self.db.deliver_one(response),"idle")

    def test_desk_refuses_bad_auth_and_category_change(self):
        path = self.root/"desk.db"
        with desk(path) as (port,token):
            with self.assertRaisesRegex(RuntimeError,"401"):
                desk_client(port,"0"*64)("1"*64,"support")
            send = desk_client(port,token)
            first = send("1"*64,"support")
            self.assertEqual(first,send("1"*64,"support"))
            with self.assertRaisesRegex(RuntimeError,"409"):
                send("1"*64,"maintenance")
            self.assertEqual(remote(path),[("1"*64,"support",first["receipt"])])
