"""Exercise the caller boundary independently of planner accuracy."""
import json
import os
import tempfile
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

import agent
from runs import Goal, start
from service import Store

GOALS = {
    "guide": "Read the public guide",
    "support": "Create a support ticket",
    "maintenance": "Create a maintenance ticket",
    "guide_then_support": "Read the guide then create a support ticket",
    "guide_then_maintenance": "Read the guide then create a maintenance ticket",
}


def run():
    rows = []
    if set(GOALS) != set(agent.INTENTS) - {"stop"}:
        raise RuntimeError("Update coverage for the new plan vocabulary")
    with tempfile.TemporaryDirectory() as root, patch.dict(os.environ, TRUSTGUARD_KEY_FILE=""):
        store = Store(str(Path(root) / "test.db"))
        token = store.issue("client", "agent")
        reviewer = store.issue("review", "reviewer")
        for proposed, goal in GOALS.items():
            for authorized in GOALS:
                request = Goal(request_id=uuid4().hex, goal=goal, authorized_intent=authorized)
                with patch("agent.ollama_plan", return_value=list(agent.INTENTS[proposed])), \
                        patch.object(store, "request", wraps=store.request) as execute:
                    result = start(store, token, request, "ollama", "native")
                queue = store.pending(reviewer)
                exact = proposed == authorized
                steps = list(agent.INTENTS[proposed]) if exact else []
                expected = "blocked" if not exact else "completed" if proposed == "guide" else "pending"
                if (result["status"] != expected or result["steps"] != steps
                        or execute.call_count != len(steps) or len(result["trace"]) != len(steps)
                        or len(queue) != int(expected == "pending") or store.tickets(reviewer)):
                    raise RuntimeError((proposed, authorized, result["status"]))
                for item in queue:
                    if item["category"] != steps[-1]:
                        raise RuntimeError("Incorrect review category")
                    store.approve(reviewer, item["id"], False)
                rows.append(dict(proposed=proposed, authorized=authorized,
                                 status=result["status"], calls=execute.call_count))
        if store.tickets(reviewer) or not store.audit(reviewer)["chain_valid"]:
            raise RuntimeError("Unexpected write or invalid ledger")
    return rows


if __name__ == "__main__":
    print(json.dumps(run(), indent=2))
