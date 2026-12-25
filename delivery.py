"""Opt-in SQLite delivery. The trusted operator selects a single loopback desk."""
import http.client
import json
import re
from integrity import sign, valid
from service import Store


class DeliveryStore(Store):
    def __init__(self, path, *, tenant="local"):
        super().__init__(path, tenant=tenant)
        with self.tx() as c:
            c.execute("""CREATE TABLE IF NOT EXISTS delivery(
                ticket INTEGER PRIMARY KEY, op TEXT UNIQUE NOT NULL, category TEXT NOT NULL,
                reference TEXT NOT NULL, tag TEXT NOT NULL, receipt INTEGER, attempts INTEGER DEFAULT 0)""")

    def on_ticket_commit(self, c, ticket, aid, category, reference):
        op = sign(self.key, "desk-id", self.tenant, aid)
        tag = sign(self.key, "desk-job", self.tenant, ticket, op, category, reference)
        c.execute("INSERT INTO delivery(ticket,op,category,reference,tag) VALUES(?,?,?,?,?)",
                  (ticket, op, category, reference, tag))

    def verify_queue(self, c):
        # A forged "delivered" flag or a deleted job must not look like an idle queue.
        audit = self.verify_rows(c)
        if not audit["chain_valid"]:
            raise ValueError("Invalid ledger")
        approvals, receipts = {}, {}
        for event in audit["events"]:
            if event.get("decision") != "ALLOW":
                continue
            if event.get("tool") == "create_ticket":
                approvals[event["reference"]] = event["category"]
            elif event.get("tool") == "desk_receipt":
                receipts[event["reference"]] = event["receipt"]
        jobs = c.execute("SELECT * FROM delivery").fetchall()
        if len(jobs) != len(approvals):
            raise ValueError("Delivery count differs from approvals")
        for row in jobs:
            fields = [row[k] for k in ("ticket","op","category","reference")]
            if not valid(self.key, row["tag"], "desk-job", self.tenant, *fields):
                raise ValueError("Invalid delivery binding")
            if (approvals.pop(row["reference"],None) != row["category"]
                    or receipts.pop(row["reference"],None) != row["receipt"]):
                raise ValueError("Delivery differs from signed history")
            if not c.execute("SELECT 1 FROM tickets t JOIN results r ON t.id=r.ticket "
                             "WHERE t.id=? AND t.category=? AND r.reference=?",
                             (row["ticket"],row["category"],row["reference"])).fetchone():
                raise ValueError("Local receipt mismatch")
        if approvals or receipts:
            raise ValueError("Unmatched delivery events")

    def deliver_one(self, send):
        # Other workers can race here. The receiving service serializes by op.
        with self.tx() as c:
            self.verify_queue(c)
            row = c.execute("SELECT * FROM delivery WHERE receipt IS NULL "
                            "ORDER BY attempts,ticket LIMIT 1").fetchone()
            if row is None:
                return "idle"
            c.execute("UPDATE delivery SET attempts=attempts+1 WHERE ticket=?", (row["ticket"],))
        response = send(row["op"], row["category"])
        if (type(response) is not dict or set(response) != {"op","category","receipt"}
                or response["op"] != row["op"] or response["category"] != row["category"]
                or type(response["receipt"]) is not int or not 0 < response["receipt"] < 2**63):
            raise ValueError("Unbound desk receipt")
        with self.tx() as c:
            current = c.execute("SELECT * FROM delivery WHERE op=?", (row["op"],)).fetchone()
            if current is None or current["tag"] != row["tag"]:
                raise ValueError("Delivery changed")
            self.verify_queue(c)
            if current["receipt"] is not None:
                if current["receipt"] != response["receipt"]:
                    raise ValueError("Conflicting desk receipt")
                return "already_confirmed"
            c.execute("UPDATE delivery SET receipt=? WHERE op=?", (response["receipt"],row["op"]))
            self.record(c, "delivery-worker", "desk_receipt", "ALLOW", "Remote ticket confirmed",
                        reference=row["reference"], receipt=response["receipt"], category=row["category"])
        return "confirmed"


def desk_client(port, token):
    if type(port) is not int or not 1 <= port <= 65535 or not re.fullmatch("[0-9a-f]{64}", token):
        raise ValueError("Invalid desk configuration")

    def send(op, category):
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        try:
            conn.request("POST", "/tickets", json.dumps({"category":category}),
                         {"Authorization":"Bearer "+token, "Idempotency-Key":op,
                          "Content-Type":"application/json"})
            res = conn.getresponse()
            if res.status not in (200,201):
                raise RuntimeError(f"Desk returned {res.status}")
            body = res.read(1025)
            if len(body)>1024:
                raise ValueError("Oversized receipt")
            return json.loads(body)
        finally:
            conn.close()
    return send
