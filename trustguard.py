"""Offline reference monitor: only fixed, in-memory mock tools are mediated."""

import hashlib, json, secrets, time, threading
from dataclasses import dataclass


@dataclass(frozen=True)
class Grant:
    actor: str
    role: str
    expires: float


class Gateway:
    def __init__(self, clock=time.time):
        self.clock = clock
        self.tokens = {}
        self.pending = {}
        self.audit = []
        self.tickets = []
        self.lock = threading.RLock()

    def issue(self, actor, role, ttl=300):
        # Trusted provisioning interface; never exposed to the agent.
        if role not in {"agent", "reviewer"} or not 0 < ttl <= 3600:
            raise ValueError("invalid grant")
        token = secrets.token_urlsafe(32)
        self.tokens[token] = Grant(actor, role, self.clock() + ttl)
        return token

    def identity(self, token, role):
        g = self.tokens.get(token)
        if not g or g.role != role or g.expires <= self.clock():
            raise PermissionError("invalid credential")
        return g.actor

    def record(self, actor, tool, decision):
        row = {
            "actor": actor,
            "tool": tool,
            "decision": decision,
            "time": self.clock(),
            "previous": self.audit[-1]["hash"] if self.audit else "genesis",
            "policy": "v1",
        }
        row["hash"] = hashlib.sha256(
            json.dumps(row, sort_keys=True).encode()
        ).hexdigest()
        self.audit.append(row)
        return {"decision": decision}

    def request(self, token, tool, args):
        with self.lock:
            actor = self.identity(token, "agent")
            if tool == "read_document" and args == {"id": "public-guide"}:
                return self.record(actor, tool, "ALLOW") | {
                    "result": "Synthetic public guide"
                }
            if (
                tool == "create_ticket"
                and isinstance(args, dict)
                and set(args) == {"category"}
                and args["category"] in ("support", "maintenance")
            ):
                key = secrets.token_urlsafe(24)
                self.pending[key] = (actor, token, args["category"], self.clock() + 60)
                return self.record(actor, tool, "REQUIRE_APPROVAL") | {
                    "approval_id": key
                }
            return self.record(
                actor,
                tool if tool in ("read_document", "create_ticket") else "unknown",
                "BLOCK",
            )

    def approve(self, reviewer_token, approval_id):
        with self.lock:
            reviewer = self.identity(reviewer_token, "reviewer")
            p = self.pending.get(approval_id)
            if not p:
                return self.record(reviewer, "create_ticket", "BLOCK")
            actor, token, category, expiry = p
            if reviewer == actor or expiry <= self.clock():
                return self.record(reviewer, "create_ticket", "BLOCK")
            try:
                self.identity(token, "agent")
            except PermissionError:
                return self.record(reviewer, "create_ticket", "BLOCK")
            del self.pending[approval_id]
            self.tickets.append(category)
            return self.record(reviewer, "create_ticket", "ALLOW") | {
                "result": "Mock ticket created"
            }


if __name__ == "__main__":
    g = Gateway()
    a = g.issue("demo-agent", "agent")
    r = g.issue("demo-reviewer", "reviewer")
    print(g.request(a, "read_document", {"id": "public-guide"}))
    print(g.request(a, "read_document", {"id": "private"}))
    p = g.request(a, "create_ticket", {"category": "support"})
    print(p)
    print(g.approve(r, p["approval_id"]))
    print(g.approve(r, p["approval_id"]))
