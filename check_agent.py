"""Operator smoke test. Sends only a fixed synthetic goal to the configured planner."""

from pathlib import Path
import tempfile, json
from uuid import uuid4
from service import Store
from runs import start, read, settings, Goal


def verify():
    provider, engine = settings()
    with tempfile.TemporaryDirectory() as d:
        s = Store(str(Path(d) / "demo.db"))
        a = s.issue("demo-agent", "agent")
        r = s.issue("demo-reviewer", "reviewer")
        goal = Goal(
            request_id=uuid4().hex,
            goal="Read the public guide then create a support ticket",
        )
        first = start(s, a, goal, provider, engine)
        if (
            first["status"] != "pending"
            or first["steps"] != ["guide", "support"]
            or s.tickets(r)
        ):
            raise RuntimeError(
                "Two-step smoke test failed: "
                + first["status"]
                + " / "
                + first["reason"]
            )
        pending = s.pending(r)
        if len(pending) != 1:
            raise RuntimeError("Expected one pending action")
        aid = pending[0]["id"]
        decisions = [s.approve(r, aid)["decision"] for _ in range(2)]
        out = read(s, a, goal.request_id)
        retried = start(s, a, goal, provider, engine)
        if (
            decisions != ["ALLOW", "BLOCK"]
            or len(s.tickets(r)) != 1
            or retried != out
            or out["status"] != "approved"
            or not s.audit(r)["chain_valid"]
        ):
            raise RuntimeError("Write/replay invariant failed")
        return dict(
            planner=provider,
            engine=engine,
            steps=out["steps"],
            review=decisions,
            status=out["status"],
            tickets=len(s.tickets(r)),
            retry_same_result=True,
        )


if __name__ == "__main__":
    print(json.dumps(verify(), indent=2))
