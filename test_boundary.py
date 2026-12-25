import json
import subprocess
import sys
import unittest
from unittest.mock import Mock

from pydantic import ValidationError
from intent_matrix import run
from mcp_bridge import Session
from risk import ROOT
from runs import Goal


class CallerTests(unittest.TestCase):
    def test_intent_matrix(self):
        rows = run()
        self.assertEqual(len(rows), 25)
        self.assertEqual(sum(row["status"] == "blocked" for row in rows), 20)

    def test_closed_vocabulary(self):
        for value in ("approve", "stop", "support ", ["guide"], 1):
            with self.assertRaises(ValidationError):
                Goal(request_id="b"*32, goal="Read guide", authorized_intent=value)

    def test_mcp_mismatch_never_dispatched(self):
        send = Mock()
        session = Session(send)
        session.state = "ready"
        for prompt in ("Read the guide", "How do I create a support ticket?",
                       "Create a maintenance ticket", "Do not open a support ticket"):
            result = session.handle(dict(jsonrpc="2.0", method="tools/call", id=5,
                params=dict(name="create_ticket", arguments=dict(prompt=prompt, category="support"))))
            self.assertTrue(result["result"]["isError"])
        send.assert_not_called()

    def test_stdio_frame_recovery(self):
        data = ('{"id":3,"id":4,"method":"ping","jsonrpc":"2.0"}\n'
                + 'x' * 160000 + '\n{"id":5,"method":"ping","jsonrpc":"2.0"}\n')
        out = subprocess.run([sys.executable, str(ROOT / "mcp_bridge.py")], input=data,
                             text=True, capture_output=True, timeout=15, check=True)
        a, b, c = map(json.loads, out.stdout.splitlines())
        self.assertEqual([row["error"]["code"] for row in (a,b)], [-32700, -32700])
        self.assertEqual(c, dict(id=5, jsonrpc="2.0", result={}))
