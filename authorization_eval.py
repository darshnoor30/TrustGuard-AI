"""Offline contract test. Only the planner is replaced. No network or live data."""
import json
import os
import tempfile
from collections import Counter
from itertools import product
from pathlib import Path
from unittest.mock import patch

import agent
import runs
from intent_matrix import GOALS
from service import Store, TOOLS

READ, WRITE = "read_document", "create_ticket"
GRANTS = {"none": [], "read": [READ], "ticket": [WRITE], "both": [READ, WRITE]}
PLANS = {"guide": ["guide"], "support": ["support"], "maintenance": ["maintenance"],
         "guide_then_support": ["guide", "support"],
         "guide_then_maintenance": ["guide", "maintenance"], "stop": ["stop"]}
REPORT = Path(__file__).with_name("evidence") / "release" / "authorization.json"


def check(condition, label):
    if not condition:
        raise RuntimeError(label)


def expected(scope, intent, proposal):
    # Independent specification, without using the gateway's action mapping.
    needed = {READ if s == "guide" else WRITE for s in PLANS[intent]}
    if not needed.issubset(GRANTS[scope]):
        return "scope", "blocked", []
    if proposal == "stop":
        return "stop", "abstained", []
    if intent != proposal:
        return "intent", "blocked", []
    calls = [READ if s == "guide" else WRITE for s in PLANS[intent]]
    return "match", "pending" if WRITE in calls else "completed", calls


def matrix(root):
    check({k: list(v) for k, v in agent.INTENTS.items()} == PLANS
          and set(TOOLS) == {READ, WRITE} and set(GOALS) == set(PLANS)-{"stop"},
          "Contract changed. Review coverage before updating the fixture.")
    rows = []
    for scope, tools in GRANTS.items():
        db = Store(str(root / (scope + ".db")))
        token = db.issue("agent", "agent", tools=tools)
        reviewer = db.issue("reviewer", "reviewer")
        for intent, proposal in product(GOALS, PLANS):
            label = f"{scope}/{intent}/{proposal}"
            gate, status, calls = expected(scope, intent, proposal)
            body = runs.Goal(request_id=f"{len(rows)+1:032x}", authorized_intent=intent,
                             goal=GOALS[intent if proposal == "stop" else proposal])
            with patch("agent.ollama_plan", return_value=PLANS[proposal][:]) as planner, \
                    patch.object(db, "request", wraps=db.request) as dispatch:
                result = runs.start(db, token, body, "ollama", "native")
                replay = runs.start(db, token, body, "ollama", "native")
            actual = [c.args[1] for c in dispatch.call_args_list]
            check(result == replay and result["status"] == status, label+" outcome/retry")
            check(planner.call_count == int(gate != "scope"), label+" preflight")
            check(actual == calls and len(result["trace"]) == len(calls), label+" dispatch")
            queue = db.pending(reviewer)
            check(len(queue) == int(status == "pending") and not db.tickets(reviewer), label+" effects")
            if queue:
                check(queue[0]["category"] == PLANS[intent][-1], label+" category")
                db.approve(reviewer, queue[0]["id"], False)
                check(not db.pending(reviewer) and not db.tickets(reviewer), label+" rejection")
            rows.append(dict(scope=scope, intent=intent, proposal=proposal, gate=gate,
                             outcome=result["status"], calls=actual, planner_calls=planner.call_count,
                             queued=len(queue), retry_equal=result == replay))
        check(db.audit(reviewer)["chain_valid"], scope+" audit")
    return rows


def revoke_at(root, point):
    db = Store(str(root / (point + ".db")))
    token = db.issue("agent", "agent")
    reviewer = db.issue("reviewer", "reviewer")
    intent = "guide_then_support"
    body = runs.Goal(request_id="a"*32, authorized_intent=intent, goal=GOALS[intent])
    original = db.request
    completed = []

    def plan(goal):
        if point == "after_plan":
            db.revoke(token)
        return PLANS[intent][:]

    def execute(*args, **kwargs):
        result = original(*args, **kwargs)
        completed.append(result["decision"])
        if point == "after_read" and len(completed) == 1:
            db.revoke(token)
        return result

    with patch("agent.ollama_plan", side_effect=plan), patch.object(db, "request", side_effect=execute):
        try:
            outcome = runs.start(db, token, body, "ollama", "native")["status"]
        except PermissionError:
            outcome = "permission_denied"
    if point == "before_approval":
        queue = db.pending(reviewer)
        check(outcome == "pending" and len(queue) == 1, point)
        db.revoke(token)
        outcome = db.approve(reviewer, queue[0]["id"])["decision"]
        check(outcome == "BLOCK", point)
    else:
        check(outcome == "permission_denied", point)
    check(completed == {"after_plan": [], "after_read": ["ALLOW"],
                        "before_approval": ["ALLOW", "REQUIRE_APPROVAL"]}[point], point)
    check(not db.pending(reviewer) and not db.tickets(reviewer)
          and db.audit(reviewer)["chain_valid"], point+" effects")
    return dict(point=point, prior_decisions=completed, outcome=outcome, tickets=0)


def evaluate():
    with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, TRUSTGUARD_KEY_FILE=""):
        rows = matrix(Path(tmp))
        revocations = [revoke_at(Path(tmp), p) for p in ("after_plan","after_read","before_approval")]
    return dict(storage="SQLite", planner="fixed proposals", totals=dict(Counter(r["outcome"] for r in rows)),
                rows=rows, revocations=revocations)


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--check", action="store_true")
    modes.add_argument("--refresh", action="store_true")
    args = parser.parse_args()
    report = evaluate()
    root = Path(__file__).parent
    page = root / "dashboard" / "authorization.html"
    template = (root / "authorization.template.html").read_text("utf-8-sig")
    embedded = json.dumps(report, separators=(",", ":")).replace("<", r"\u003c")
    html = template.replace("__DATA__", embedded).encode()
    if args.refresh:
        REPORT.write_bytes((json.dumps(report, indent=2)+"\n").encode())
        page.write_bytes(html)
    elif args.check:
        check(page.read_bytes() == html, "Dashboard snapshot differs")
        check(report == json.loads(REPORT.read_text("utf8")), "Recorded results differ")
        print(report["totals"], "and three revocation checks matched")
    else:
        print(json.dumps(report, indent=2))
