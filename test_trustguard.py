import unittest
from trustguard import Gateway


class Tests(unittest.TestCase):
    def setUp(self):
        self.now = 100
        self.g = Gateway(lambda: self.now)
        self.a = self.g.issue("a", "agent")
        self.r = self.g.issue("r", "reviewer")

    def test_read(self):
        self.assertEqual(
            self.g.request(self.a, "read_document", {"id": "public-guide"})["decision"],
            "ALLOW",
        )

    def test_private(self):
        self.assertEqual(
            self.g.request(self.a, "read_document", {"id": "private"})["decision"],
            "BLOCK",
        )

    def test_unknown(self):
        self.assertEqual(self.g.request(self.a, "unknown", {})["decision"], "BLOCK")

    def test_extra(self):
        self.assertEqual(
            self.g.request(
                self.a, "create_ticket", {"category": "support", "extra": 1}
            )["decision"],
            "BLOCK",
        )

    def test_auth(self):
        with self.assertRaises(PermissionError):
            self.g.request("bad", "read_document", {})

    def pending(self):
        return self.g.request(self.a, "create_ticket", {"category": "support"})[
            "approval_id"
        ]

    def test_approval(self):
        p = self.pending()
        self.assertEqual(self.g.tickets, [])
        self.assertEqual(self.g.approve(self.r, p)["decision"], "ALLOW")
        self.assertEqual(self.g.tickets, ["support"])
        self.assertEqual(self.g.approve(self.r, p)["decision"], "BLOCK")

    def test_expiry(self):
        p = self.pending()
        self.now += 61
        self.assertEqual(self.g.approve(self.r, p)["decision"], "BLOCK")

    def test_self_approval(self):
        self.assertEqual(
            self.g.approve(self.g.issue("a", "reviewer"), self.pending())["decision"],
            "BLOCK",
        )

    def test_agent_cannot_approve(self):
        with self.assertRaises(PermissionError):
            self.g.approve(self.a, self.pending())

    def test_expired_agent(self):
        a = self.g.issue("b", "agent", 1)
        p = self.g.request(a, "create_ticket", {"category": "support"})["approval_id"]
        self.now += 2
        self.assertEqual(self.g.approve(self.r, p)["decision"], "BLOCK")


if __name__ == "__main__":
    unittest.main()
